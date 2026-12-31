"""
IMAP-Zugriff (SSOT): Verbindung, Ordner, Abruf und Verschieben.

Regeln, die Mailverlust verhindern:
- Adressiert wird nur über UIDs. Sequenznummern verschieben sich, sobald ein
  anderes Programm eine Mail löscht.
- Gelöscht wird erst, wenn der Server die Kopie bestätigt hat.
- Abgerufen wird mit BODY.PEEK, damit Mails ungelesen bleiben.
"""

import email
import email.message
import imaplib
import logging
import re
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from constants import (
    IMAP_CONNECTION_TIMEOUT,
    IMAP_FETCH_CHUNK_SIZE,
    JUNK_KEYWORDS,
    MAX_EMAIL_SUBJECT_LENGTH,
    NOT_JUNK_KEYWORDS,
)
from utils import decode_header_safe, extract_sender

Account = dict[str, Any]

_UID_RE = re.compile(rb"UID (\d+)")
_HEADER_QUERY = "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM SUBJECT DATE)])"


@contextmanager
def imap_connection(
    account: Account, folder: str | None = None, readonly: bool = False
) -> Iterator[imaplib.IMAP4_SSL]:
    """Öffnet eine angemeldete Verbindung und schließt sie garantiert wieder.

    Beendet wird nur mit LOGOUT. CLOSE und EXPUNGE würden auch Mails entfernen,
    die ein anderes Mailprogramm zum Löschen vorgemerkt hat.
    """
    print(f"🔌 Verbinde zu {account['server']}:{account['port']} ({account['name']})...")
    mail = imaplib.IMAP4_SSL(
        account["server"], int(account["port"]), timeout=IMAP_CONNECTION_TIMEOUT
    )
    try:
        mail.login(account["user"], account["password"])
        # Viele Server nennen MOVE und UIDPLUS erst nach der Anmeldung
        _, data = mail.capability()
        if data and data[0]:
            mail.capabilities = tuple(data[0].decode().upper().split())
        if folder:
            select_folder(mail, folder, readonly=readonly)
        yield mail
    finally:
        try:
            mail.logout()
        except (imaplib.IMAP4.error, OSError) as e:
            logging.warning(f"IMAP-Logout fehlgeschlagen ({account['name']}): {e}")


# ============================================
# Ordner
# ============================================


def _quote(folder: str) -> str:
    """Setzt Ordnernamen in Anführungszeichen (nötig bei Leerzeichen)."""
    if folder.startswith('"') and folder.endswith('"'):
        return folder
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


def select_folder(mail: imaplib.IMAP4_SSL, folder: str, readonly: bool = False) -> None:
    """Öffnet einen Ordner oder löst RuntimeError aus."""
    status, _ = mail.select(_quote(folder), readonly=readonly)
    if status != "OK":
        raise RuntimeError(f"Ordner kann nicht geöffnet werden: {folder}")


def resolve_folder(mail: imaplib.IMAP4_SSL, name: str, create: bool = False) -> str | None:
    """Liefert den tatsächlichen Ordnernamen auf dem Server.

    Manche Server (z.B. kasserver.com) legen Ordner unter "INBOX." ab. Der hier
    gefundene Name muss zum Verschieben verwendet werden, nicht der konfigurierte.
    """
    candidates = (name, f"INBOX.{name}")
    for candidate in candidates:
        if mail.status(_quote(candidate), "(MESSAGES)")[0] == "OK":
            return candidate
    if create:
        for candidate in candidates:
            if mail.create(_quote(candidate))[0] == "OK":
                logging.info(f"IMAP-Ordner erstellt: {candidate}")
                print(f"   📁 Ordner '{candidate}' wurde angelegt")
                return candidate
    logging.warning(f"IMAP-Ordner nicht gefunden: {name}")
    return None


# ============================================
# Suchen und Abrufen
# ============================================


def search_uids(
    mail: imaplib.IMAP4_SSL, days_back: int | None = None, criteria: str = ""
) -> list[bytes]:
    """UIDs im geöffneten Ordner, älteste zuerst.

    Zum Löschen vorgemerkte Mails zählen nicht. Mailprogramme lassen sie beim
    Verschieben oft am alten Ort zurück.
    """
    query = f"UNDELETED {criteria}".strip()
    if days_back is not None:
        since = datetime.now() - timedelta(days=days_back)
        query = f"{query} SINCE {imap_date(since)}"
    status, data = mail.uid("SEARCH", query)
    if status != "OK":
        raise RuntimeError("IMAP-Suche fehlgeschlagen")
    return data[0].split() if data and data[0] else []


def imap_date(moment: datetime) -> str:
    """IMAP-Datum. strftime("%b") wäre sprachabhängig ("Mai", "Dez")."""
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    return f"{moment.day:02d}-{months[moment.month - 1]}-{moment.year}"


def fetch_headers(
    mail: imaplib.IMAP4_SSL, uids: list[bytes]
) -> dict[bytes, email.message.Message]:
    """Holt Message-ID, From, Subject und Date gebündelt, ohne die Mails zu laden."""
    headers: dict[bytes, email.message.Message] = {}
    for start in range(0, len(uids), IMAP_FETCH_CHUNK_SIZE):
        chunk = b",".join(uids[start : start + IMAP_FETCH_CHUNK_SIZE]).decode()
        status, data = mail.uid("FETCH", chunk, _HEADER_QUERY)
        if status != "OK":
            raise RuntimeError("IMAP-Header-Abruf fehlgeschlagen")
        for index, item in enumerate(data):
            if not isinstance(item, tuple):
                continue
            # Die UID steht je nach Server vor oder hinter dem Header-Block
            tail = data[index + 1] if index + 1 < len(data) else b""
            match = _UID_RE.search(item[0]) or (
                _UID_RE.search(tail) if isinstance(tail, bytes) else None
            )
            if match:
                headers[match.group(1)] = email.message_from_bytes(item[1])
    return headers


def fetch_raw(mail: imaplib.IMAP4_SSL, uid: bytes) -> bytes | None:
    """Lädt eine vollständige Mail, ohne sie als gelesen zu markieren."""
    status, data = mail.uid("FETCH", uid.decode(), "(BODY.PEEK[])")
    if status == "OK":
        for item in data:
            if isinstance(item, tuple):
                return bytes(item[1])
    logging.error(f"Abruf fehlgeschlagen für UID {uid.decode()}")
    return None


def _delivery(mail: imaplib.IMAP4_SSL, uid: bytes) -> tuple[datetime | None, set[str]]:
    """Ankunftsdatum laut Server und Markierungen einer Mail."""
    status, data = mail.uid("FETCH", uid.decode(), "(INTERNALDATE FLAGS)")
    answer = b" ".join(item for item in data if isinstance(item, bytes))
    arrived = imaplib.Internaldate2tuple(answer) if status == "OK" else None
    if arrived is None:
        return None, set()
    flags = {flag.decode(errors="replace") for flag in imaplib.ParseFlags(answer)}
    return datetime.fromtimestamp(time.mktime(arrived)), flags


def arrived_at(mail: imaplib.IMAP4_SSL, uid: bytes) -> datetime | None:
    """Wann der Server die Mail angenommen hat. Der Absender kann das nicht fälschen."""
    return _delivery(mail, uid)[0]


def is_new_delivery(mail: imaplib.IMAP4_SSL, uid: bytes, since: datetime) -> bool:
    """True, wenn die Mail nach diesem Zeitpunkt zugestellt und nicht verschoben wurde.

    Beim Verschieben bleiben Ankunftsdatum und Markierungen erhalten. Eine neue
    Zustellung kam später an und trägt keine Spam-Markierung, in keiner Richtung.
    """
    arrived, flags = _delivery(mail, uid)
    if arrived is None:
        return False
    marked = flags & {*JUNK_KEYWORDS, *NOT_JUNK_KEYWORDS}
    return not marked and arrived > since


# ============================================
# Verändern
# ============================================


def move_message(mail: imaplib.IMAP4_SSL, uid: bytes, target: str) -> bool:
    """Verschiebt eine Mail. False bedeutet: Sie liegt unverändert am alten Ort."""
    uid_str = uid.decode()
    if "MOVE" in mail.capabilities:
        status, detail = mail.uid("MOVE", uid_str, _quote(target))
        if status != "OK":
            logging.error(f"MOVE nach '{target}' abgelehnt (UID {uid_str}): {detail}")
        return status == "OK"

    status, detail = mail.uid("COPY", uid_str, _quote(target))
    if status != "OK":
        logging.error(f"COPY nach '{target}' abgelehnt (UID {uid_str}): {detail}")
        return False

    # Ab hier existiert die Kopie. Schlägt das Löschen fehl, liegt die Mail doppelt.
    status, detail = mail.uid("STORE", uid_str, "+FLAGS", "(\\Deleted)")
    if status != "OK":
        logging.warning(f"Original konnte nicht gelöscht werden (UID {uid_str}): {detail}")
    elif "UIDPLUS" in mail.capabilities:
        mail.uid("EXPUNGE", uid_str)
    else:
        mail.expunge()  # ältere Server können nicht gezielt löschen
    return True


def mark_as_read(mail: imaplib.IMAP4_SSL, uid: bytes) -> None:
    """Markiert eine Mail als gelesen."""
    mail.uid("STORE", uid.decode(), "+FLAGS", "(\\Seen)")


def mark_junk(mail: imaplib.IMAP4_SSL, uids: list[bytes], junk: bool) -> None:
    """Setzt die Spam-Markierung für Mailprogramme und entfernt die gegenteilige.

    Die Markierung ist eine Zugabe: Lehnt der Server sie ab, läuft der Filter weiter.
    """
    add, remove = JUNK_KEYWORDS, NOT_JUNK_KEYWORDS
    if not junk:
        add, remove = remove, add
    for start in range(0, len(uids), IMAP_FETCH_CHUNK_SIZE):
        chunk = b",".join(uids[start : start + IMAP_FETCH_CHUNK_SIZE]).decode()
        for action, keywords in (("-FLAGS", remove), ("+FLAGS", add)):
            try:
                status, detail = mail.uid("STORE", chunk, action, f"({' '.join(keywords)})")
            except imaplib.IMAP4.abort:
                raise  # Verbindung verloren
            except imaplib.IMAP4.error as e:
                status, detail = "BAD", [str(e)]
            if status != "OK":
                logging.warning(f"Spam-Markierung abgelehnt ({action}): {detail}")


def find_junk(mail: imaplib.IMAP4_SSL) -> list[bytes]:
    """Mails im geöffneten Ordner, die als Spam markiert sind."""
    return search_uids(mail, criteria=f"KEYWORD {JUNK_KEYWORDS[0]}")


def find_unmarked_junk(mail: imaplib.IMAP4_SSL) -> list[bytes]:
    """Mails im geöffneten Spam-Ordner, die nicht eindeutig als Spam markiert sind."""
    return search_uids(mail, criteria=f"OR UNKEYWORD {JUNK_KEYWORDS[0]} KEYWORD {NOT_JUNK_KEYWORDS[0]}")


# ============================================
# Wiederherstellen (unspam, unspam-newsletter, audit)
# ============================================


@dataclass(frozen=True)
class FoundMail:
    """Eine Mail im Spam-Ordner, die wiederhergestellt werden soll."""

    uid: bytes
    sender: str
    subject: str


def find_in_spam(account: Account, matches: Callable[[str], bool]) -> list[FoundMail]:
    """Mails im Spam-Ordner, deren Absender die Bedingung erfüllt."""
    with imap_connection(account, account["spam_folder"], readonly=True) as mail:
        headers = fetch_headers(mail, search_uids(mail))
    return [
        FoundMail(uid, sender, decode_header_safe(msg.get("Subject")))
        for uid, msg in headers.items()
        if (sender := extract_sender(msg)) and matches(sender)
    ]


def print_found(mails: Iterable[FoundMail]) -> None:
    """Listet gefundene Mails auf."""
    for found in mails:
        print(f"   {found.sender} | {found.subject[:MAX_EMAIL_SUBJECT_LENGTH]}")


def restore_from_spam(account: Account, mails: Iterable[FoundMail], target: str) -> int:
    """Verschiebt gefundene Mails aus dem Spam-Ordner. Gibt die Anzahl zurück."""
    restored = 0
    with imap_connection(account, account["spam_folder"]) as mail:
        folder = resolve_folder(mail, target)
        if folder is None:
            print(f"❌ Ordner '{target}' nicht gefunden")
            return 0
        for found in mails:
            # Vor dem Verschieben, danach hat die Mail eine neue UID. Scheitert es,
            # setzt der nächste Filterlauf die Markierung wieder.
            mark_junk(mail, [found.uid], junk=False)
            if move_message(mail, found.uid, folder):
                restored += 1
                logging.info(
                    f"Wiederhergestellt nach '{folder}': {found.subject} "
                    f"von {found.sender} ({account['name']})"
                )
            else:
                print(f"⚠️  Nicht verschoben: {found.sender}")
    return restored
