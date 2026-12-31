#!/usr/bin/env python3
"""
Zeigt die IMAP-Ordner aller Konten und prüft den konfigurierten Spam-Ordner.

    python scripts/list_folders.py          # normale Ordner
    python scripts/list_folders.py --all    # auch System-Ordner wie [Gmail]/...
"""

import argparse
import re

from config import get_accounts
from imap_utils import Account, imap_connection

_SPAM_KEYWORDS = ("spam", "junk", "trash", "papierkorb", "gelöscht")


def _folder_name(line: bytes) -> str:
    """Letztes Element einer LIST-Antwort, z.B. '(\\HasNoChildren) "." "INBOX.Spam"'."""
    text = line.decode("utf-8", errors="replace")
    match = re.search(r'(?:"((?:[^"\\]|\\.)*)"|(\S+))\s*$', text)
    return (match.group(1) or match.group(2) or text) if match else text


def show_folders(account: Account, show_all: bool) -> None:
    """Listet die Ordner eines Kontos auf und markiert mögliche Spam-Ordner."""
    with imap_connection(account) as mail:
        _, lines = mail.list()
    names = [_folder_name(line) for line in lines if isinstance(line, bytes)]
    for name in names:
        if show_all or not name.startswith(("[", ".")):
            is_candidate = any(keyword in name.lower() for keyword in _SPAM_KEYWORDS)
            print(f"   {'👉' if is_candidate else '  '} {name}")

    configured = account["spam_folder"].strip('"')
    if configured in names:
        print(f"   ✅ Spam-Ordner '{configured}' gefunden")
    else:
        print(f"   ⚠️  Spam-Ordner '{configured}' fehlt. 'spam_folder' in accounts.yaml anpassen (👉)")


def main() -> None:
    parser = argparse.ArgumentParser(description="IMAP-Ordner anzeigen")
    parser.add_argument("-a", "--all", action="store_true", help="Auch System-Ordner anzeigen")
    args = parser.parse_args()
    for account in get_accounts():
        print(f"\n📬 {account['name']}")
        try:
            show_folders(account, args.all)
        except Exception as e:  # ein gestörtes Konto soll die übrigen nicht blockieren
            print(f"   ❌ {e}")


if __name__ == "__main__":
    main()
