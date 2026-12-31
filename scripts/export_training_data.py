#!/usr/bin/env python3
"""
Exportiert Mails aus einem Konto als Trainingsbeispiele.

    python scripts/export_training_data.py spam --account 0 --limit 500
    python scripts/export_training_data.py ham --account 0 --limit 200

spam: neueste Mails aus dem Spam-Ordner, ohne die vom Filter selbst verschobenen.
ham:  60 % gesendete Mails, 40 % gelesene Mails von Whitelist-Absendern.
"""

import argparse
import imaplib
import sys
from collections.abc import Callable

from tqdm import tqdm

from config import LEDGER_PATH, TRAINING_DIR, get_accounts
from constants import HAM, SENT_FOLDER_CANDIDATES, SPAM
from imap_utils import (
    Account,
    fetch_headers,
    fetch_raw,
    imap_connection,
    resolve_folder,
    search_uids,
    select_folder,
)
from learning import Ledger
from list_manager import ListManager
from log_setup import setup_logging
from utils import extract_sender, message_key, parse_mail

_SENT_SHARE = 0.6


def _save(mail: imaplib.IMAP4_SSL, uids: list[bytes], category: str, source: str) -> int:
    """Speichert Mails unter einem Inhalts-Hash, damit frühere Exporte erhalten bleiben."""
    folder = TRAINING_DIR / category.lower()
    folder.mkdir(parents=True, exist_ok=True)
    saved = 0
    for uid in tqdm(uids, desc=f"Export {category} ({source})"):
        if raw := fetch_raw(mail, uid):
            path = folder / f"{source}_{parse_mail(raw).content_hash}.eml"
            saved += not path.exists()
            path.write_bytes(raw)
    return saved


def export_spam(account: Account, limit: int, days: int) -> int:
    """Exportiert Spam, der nicht auf einem Urteil des Filters beruht."""
    with Ledger.open(LEDGER_PATH) as ledger:
        own_verdicts = {
            key
            for key, placement in ledger.placements(account["name"]).items()
            if placement.category == SPAM and not placement.corrected
        }
    with imap_connection(account, account["spam_folder"], readonly=True) as mail:
        headers = fetch_headers(mail, search_uids(mail, days))
        uids = [uid for uid, header in headers.items() if message_key(header) not in own_verdicts]
        return _save(mail, uids[-limit:], SPAM, "spam")


def export_ham(account: Account, limit: int, days: int) -> int:
    """Exportiert gesendete Mails und gelesene Mails bekannter Absender."""
    lists = ListManager()
    lists.load_user_lists()
    is_known: Callable[[str], object] = lists.whitelist.find_sender
    sent_limit = int(limit * _SENT_SHARE)

    with imap_connection(account) as mail:
        saved = 0
        for name in SENT_FOLDER_CANDIDATES:
            if folder := resolve_folder(mail, name):
                select_folder(mail, folder, readonly=True)
                saved += _save(mail, search_uids(mail)[-sent_limit:], HAM, "ham_sent")
                break
        else:
            print("⚠️  Kein Ordner für gesendete Mails gefunden")

        select_folder(mail, "INBOX", readonly=True)
        headers = fetch_headers(mail, search_uids(mail, days, "SEEN"))
        uids = [uid for uid, header in headers.items() if is_known(extract_sender(header))]
        return saved + _save(mail, uids[-(limit - sent_limit) :], HAM, "ham_inbox")


def main() -> None:
    parser = argparse.ArgumentParser(description="Trainingsbeispiele aus IMAP exportieren")
    parser.add_argument("mode", choices=["spam", "ham"])
    parser.add_argument("--account", type=int, required=True, help="Index in accounts.yaml, ab 0")
    parser.add_argument("--limit", type=int, help="Maximale Anzahl (Standard: spam 500, ham 200)")
    parser.add_argument("--days", type=int, help="Zeitraum in Tagen (Standard: spam 90, ham 14)")
    args = parser.parse_args()
    setup_logging()

    accounts = get_accounts()
    if not 0 <= args.account < len(accounts):
        names = ", ".join(f"[{index}] {acc['name']}" for index, acc in enumerate(accounts))
        sys.exit(f"❌ Konto {args.account} gibt es nicht. Verfügbar: {names}")
    account = accounts[args.account]

    if args.mode == "spam":
        saved = export_spam(account, args.limit or 500, args.days or 90)
    else:
        saved = export_ham(account, args.limit or 200, args.days or 14)
    print(f"✅ {saved} neue Beispiele gespeichert. Nächster Schritt: make train")


if __name__ == "__main__":
    main()
