"""
E-Mail-Parsing (SSOT).

Training, Betrieb und Benchmark nutzen dieselbe Funktion parse_mail(). Nur so
sieht das Modell im Betrieb dieselbe Darstellung wie im Training.
"""

import email
import email.errors
import email.header
import email.message
import email.utils
import hashlib
import ipaddress
import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from html.parser import HTMLParser

import dns.exception
import dns.resolver

from constants import DNSBL_SERVERS, DNSBL_TIMEOUT, EMAIL_PREVIEW_MAX_LENGTH

# Platzhalter aus Samples, die Versionen bis v0.6.0 gespeichert haben. Er kam nur
# in Spam-Beispielen vor und machte leere Mails dadurch verdächtig.
_LEGACY_EMPTY_BODY = "[Leerer Body]"

_AUTH_RESULT_RE = re.compile(r"(?:^|[\s;])(spf|dkim)\s*=\s*(\w+)", re.IGNORECASE)
_RECEIVED_IP_RE = re.compile(r"\[(\d{1,3}(?:\.\d{1,3}){3})\]")


@dataclass(frozen=True)
class ParsedMail:
    """Alles, was die Pipeline über eine Mail wissen muss."""

    sender: str
    subject: str
    body: str
    key: str = ""
    auth: dict[str, str] = field(default_factory=dict)
    sender_ip: str | None = None
    bulk: bool = False  # Rundmail mit Abmelde-Header
    forged: bool = False  # Whitelist-Absender ohne die gewohnte Signatur

    @property
    def content_hash(self) -> str:
        """Erkennt inhaltsgleiche Mails unabhängig von der Message-ID."""
        content = f"{self.subject}\n{self.body[:200]}"
        return hashlib.sha256(content.encode(errors="replace")).hexdigest()[:16]


def parse_mail(raw: bytes | email.message.Message) -> ParsedMail:
    """Zerlegt eine Mail in die Felder, die Filter und Training verwenden."""
    msg = email.message_from_bytes(raw) if isinstance(raw, bytes) else raw
    return ParsedMail(
        sender=extract_sender(msg),
        subject=decode_header_safe(msg.get("Subject")),
        body=extract_body(msg),
        key=message_key(msg),
        auth=extract_auth_results(msg),
        sender_ip=extract_sender_ip(msg),
        bulk="List-Unsubscribe" in msg,
    )


def message_key(msg: email.message.Message) -> str:
    """Stabiler Schlüssel einer Mail, auch nach dem Verschieben in andere Ordner."""
    message_id = str(msg.get("Message-ID") or "").strip()
    if message_id:
        return message_id
    parts = "\n".join(str(msg.get(name) or "") for name in ("From", "Date", "Subject"))
    return "sha256:" + hashlib.sha256(parts.encode(errors="replace")).hexdigest()


def extract_sender(msg: email.message.Message) -> str:
    """Absender-Adresse in Kleinbuchstaben, leer falls nicht vorhanden."""
    return email.utils.parseaddr(str(msg.get("From") or ""))[1].lower()


def decode_header_safe(value: object) -> str:
    """Dekodiert einen RFC-2047-Header, fällt bei Fehlern auf den Rohwert zurück."""
    if not value:
        return ""
    try:
        parts = email.header.decode_header(str(value))
    except email.errors.HeaderParseError as e:
        logging.warning(f"Header-Dekodierung fehlgeschlagen: {e}")
        return str(value)
    return "".join(
        _decode_bytes(part, encoding) if isinstance(part, bytes) else part
        for part, encoding in parts
    )


def _decode_bytes(data: bytes, charset: str | None) -> str:
    try:
        return data.decode(charset or "utf-8", errors="replace")
    except (LookupError, ValueError):  # unbekannt ("unknown-8bit") oder unbrauchbar ("undefined")
        return data.decode("utf-8", errors="replace")


class _TextExtractor(HTMLParser):
    """Sammelt sichtbaren Text aus HTML."""

    _HIDDEN = frozenset(["style", "script", "head"])

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # <body> beendet einen nicht geschlossenen <head>
        if tag == "body":
            self._hidden_depth = 0
        elif tag in self._HIDDEN:
            self._hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self._HIDDEN and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth:
            self.chunks.append(data)


def _part_text(part: email.message.Message) -> str:
    payload = part.get_payload(decode=True)
    if not isinstance(payload, bytes):
        return ""
    return _decode_bytes(payload, part.get_content_charset())


def extract_body(msg: email.message.Message) -> str:
    """Textanfang der Mail: text/plain bevorzugt, sonst Text aus dem HTML-Teil."""
    plain = html = ""
    for part in msg.walk():
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        content_type = part.get_content_type()
        if content_type == "text/plain" and not plain.strip():
            plain = _part_text(part)
        elif content_type == "text/html" and not html.strip():
            html = _part_text(part)

    if not plain.strip() and html:
        extractor = _TextExtractor()
        extractor.feed(html)
        plain = " ".join(extractor.chunks)

    text = " ".join(plain.replace(_LEGACY_EMPTY_BODY, "").split())
    return text[:EMAIL_PREVIEW_MAX_LENGTH]


# ============================================
# Authentifizierung und Absender-IP
# ============================================


def extract_auth_results(msg: email.message.Message) -> dict[str, str]:
    """Liest SPF und DKIM aus Authentication-Results. Ein 'fail' hat Vorrang."""
    results = {"spf": "none", "dkim": "none"}
    for header in msg.get_all("Authentication-Results", []):
        for name, value in _AUTH_RESULT_RE.findall(str(header)):
            key, result = name.lower(), value.lower()
            if results[key] in ("none", "pass") or result == "fail":
                results[key] = result
    return results


def extract_sender_ip(msg: email.message.Message) -> str | None:
    """Erste öffentliche IPv4 aus den Received-Headern (oberster Header zuerst)."""
    for header in msg.get_all("Received", []):
        for candidate in _RECEIVED_IP_RE.findall(str(header)):
            try:
                if ipaddress.ip_address(candidate).is_global:
                    return str(candidate)
            except ValueError:
                continue
    return None


@lru_cache(maxsize=4096)
def check_dnsbl(ip: str) -> str | None:
    """Name der ersten DNS-Blockliste, die die IPv4 führt, sonst None.

    Antworten aus 127.255.255.0/24 sind Fehlercodes (etwa bei Abfragen über
    öffentliche DNS-Server) und zählen nicht als Treffer.
    """
    reversed_ip = ".".join(reversed(ip.split(".")))
    for host, name in DNSBL_SERVERS:
        try:
            answers = dns.resolver.resolve(f"{reversed_ip}.{host}", "A", lifetime=DNSBL_TIMEOUT)
        except dns.exception.DNSException:
            continue  # nicht gelistet, Timeout oder DNS-Fehler
        codes = [str(answer) for answer in answers]
        if any(code.startswith("127.") and not code.startswith("127.255.255.") for code in codes):
            return name
        logging.warning(f"DNSBL {name} liefert Fehlercode {codes}, Ergebnis ignoriert")
    return None
