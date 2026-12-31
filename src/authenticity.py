"""
Echtheit von Whitelist-Absendern: prüft die DKIM-Signatur selbst.

Viele Mailserver vermerken kein Prüfergebnis. Ohne eigene Prüfung käme jede Mail
durch, die einen Absender von der Whitelist nur behauptet. Manche echte Absender
signieren allerdings nie. Verdächtig ist deshalb nur eine fehlende oder ungültige
Signatur bei einem Absender, der sonst immer gültig signiert.
"""

import logging
import re
from datetime import datetime
from enum import Enum

import dkim
import dns.exception
import dns.resolver

from constants import DKIM_MAX_SIGNATURES, DKIM_TIMEOUT
from ledger import Ledger
from utils import domain_of

_EXPIRED = "x= value is past"  # Fehlertext von dkimpy, eine eigene Fehlerklasse gibt es nicht


class Signature(Enum):
    """Ergebnis der DKIM-Prüfung."""

    VALID = "gültig"
    INVALID = "fehlt oder ungültig"
    EXPIRED = "abgelaufen"
    UNKNOWN = "nicht prüfbar"


class _KeyLookup:
    """DNS-Abfrage, die einen Ausfall von „kein Schlüssel vorhanden“ unterscheidet.

    dkimpy meldet beides als ungültige Signatur. Bei einer Netzstörung gälten dann
    alle echten Absender als gefälscht.
    """

    def __init__(self) -> None:
        self.failed = False

    def __call__(self, name: bytes, timeout: int = DKIM_TIMEOUT) -> bytes | None:
        self.failed = False
        try:
            answer = dns.resolver.resolve(name.decode(), "TXT", lifetime=timeout)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return None
        except dns.exception.DNSException as e:
            logging.warning(f"DKIM-Schlüssel nicht abrufbar ({name.decode()}): {e}")
            self.failed = True
            return None
        return b"".join(answer[0].strings)


def check_signature(
    raw: bytes, sender_domain: str, arrived: datetime | None = None
) -> Signature:
    """Sucht eine gültige Signatur, die zur Absender-Domain gehört.

    arrived ist der Zeitpunkt der Zustellung. Eine Signatur, die damals galt und
    erst seither abgelaufen ist, zählt als gültig.
    """
    try:
        message = dkim.DKIM(raw, timeout=DKIM_TIMEOUT)
    except dkim.DKIMException:
        return Signature.INVALID
    lookup = _KeyLookup()
    count = sum(name.lower() == b"dkim-signature" for name, _ in message.headers)
    result = Signature.INVALID
    for index in range(min(count, DKIM_MAX_SIGNATURES)):
        try:
            valid = _verify(message, index, lookup, arrived)
        except dkim.ValidationError as e:
            if _EXPIRED in str(e) and result is Signature.INVALID:
                result = Signature.EXPIRED
            continue
        except Exception as e:  # die Mail stammt von Fremden und kann beliebig kaputt sein
            logging.debug(f"DKIM-Prüfung fehlgeschlagen: {e}")
            continue
        if not _belongs_together(sender_domain, _domain(message)):
            continue
        if valid:
            return Signature.VALID
        if lookup.failed:
            result = Signature.UNKNOWN
    return result


def _verify(
    message: dkim.DKIM, index: int, lookup: _KeyLookup, arrived: datetime | None
) -> bool:
    """Wie message.verify, misst das Ablaufdatum aber am Tag der Zustellung.

    dkimpy vergleicht mit der aktuellen Uhrzeit. War der Rechner länger aus, gälten
    echte Mails sonst als gefälscht.
    """
    try:
        return bool(message.verify(idx=index, dnsfunc=lookup))
    except dkim.ValidationError as e:
        fields = message.signature_fields
        if _EXPIRED not in str(e) or arrived is None or int(fields[b"x"]) < arrived.timestamp():
            raise
    headers = [header for header in message.headers if header[0].lower() == b"dkim-signature"]
    signed_names = [name.lower() for name in re.split(rb"\s*:\s*", fields[b"h"])]
    message.domain = fields[b"d"]
    return bool(message.verify_sig(fields, signed_names, headers[index], lookup))


def _domain(message: dkim.DKIM) -> str:
    return (message.domain or b"").decode(errors="replace").lower()


def _belongs_together(sender: str, signer: str) -> bool:
    """Gleiche Domain oder eine ist Subdomain der anderen."""
    if "." not in signer:
        return False
    return sender == signer or sender.endswith(f".{signer}") or signer.endswith(f".{sender}")


def is_forged(
    ledger: Ledger,
    entry: str,
    sender: str,
    raw: bytes,
    arrived: datetime | None = None,
    *,
    learn: bool = True,
) -> bool:
    """True, wenn ein Whitelist-Absender diesmal nicht wie gewohnt signiert hat.

    entry ist der Whitelist-Eintrag. So gilt die Erfahrung mit firma.de auch für
    eine erfundene Subdomain von firma.de. learn=False verändert nichts (Dry-Run).
    """
    signature = check_signature(raw, domain_of(sender), arrived)
    always_signs = ledger.always_signs(entry)
    if signature is Signature.UNKNOWN:
        return False
    if always_signs:
        return signature is not Signature.VALID
    if learn and always_signs is None and signature is not Signature.EXPIRED:
        ledger.record_signer(entry, signature is Signature.VALID)
    return False
