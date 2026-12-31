#!/usr/bin/env python3
"""
Holt Mails von Whitelist-Absendern aus dem Spam-Ordner zurück in den Posteingang.

    python scripts/unspam.py                       # mit Nachfrage
    python scripts/unspam.py adresse@firma.de --auto   # vorher auf die Whitelist setzen
    python scripts/unspam.py --dry-run             # nur anzeigen
"""

import argparse

import list_store
from config import get_accounts
from imap_utils import find_in_spam, print_found, restore_from_spam
from list_manager import ListManager
from log_setup import setup_logging


def main() -> None:
    parser = argparse.ArgumentParser(description="Mails von Whitelist-Absendern wiederherstellen")
    parser.add_argument("entry", nargs="?", help="Adresse oder Domain zuerst auf die Whitelist setzen")
    parser.add_argument("--auto", action="store_true", help="Ohne Nachfrage wiederherstellen")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts verschieben")
    args = parser.parse_args()
    setup_logging()

    if args.entry and args.dry_run:
        print("ℹ️  Dry-Run: Die Whitelist wird nicht verändert")
    elif args.entry:
        added = list_store.add_entry("whitelist", args.entry)
        print(f"✅ {args.entry} " + ("auf die Whitelist gesetzt" if added else "steht schon auf der Whitelist"))

    lists = ListManager()
    lists.load_user_lists()

    def is_wanted(sender: str) -> bool:
        on_whitelist = lists.whitelist.find_sender(sender) is not None
        return on_whitelist or bool(args.entry and list_store.matches_entry(sender, args.entry))

    for account in get_accounts():
        print(f"\n📬 {account['name']}")
        try:
            found = find_in_spam(account, is_wanted)
            print_found(found)
            if not found:
                print("   Keine passenden Mails im Spam-Ordner")
            elif args.dry_run:
                print(f"   🔍 Dry-Run: {len(found)} Mail(s) würden zurückgeholt")
            elif args.auto or input(f"   {len(found)} Mail(s) zurückholen? (j/n) ").lower().startswith("j"):
                print(f"   ✅ {restore_from_spam(account, found, 'INBOX')} zurückgeholt")
        except Exception as e:  # ein gestörtes Konto soll die übrigen nicht blockieren
            print(f"   ❌ {e}")


if __name__ == "__main__":
    main()
