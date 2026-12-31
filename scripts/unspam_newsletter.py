#!/usr/bin/env python3
"""
Verschiebt Newsletter eines Absenders aus dem Spam- in den Newsletter-Ordner.

    python scripts/unspam_newsletter.py news@substack.com
    python scripts/unspam_newsletter.py substack.com --dry-run
"""

import argparse

from config import NEWSLETTER_FOLDER, get_accounts
from imap_utils import find_in_spam, print_found, restore_from_spam
from list_store import matches_entry
from log_setup import setup_logging


def main() -> None:
    parser = argparse.ArgumentParser(description="Newsletter aus dem Spam-Ordner verschieben")
    parser.add_argument("sender", help="Adresse oder Domain")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts verschieben")
    args = parser.parse_args()
    setup_logging()

    for account in get_accounts():
        print(f"\n📬 {account['name']}")
        try:
            found = find_in_spam(account, lambda sender: matches_entry(sender, args.sender))
            print_found(found)
            if not found:
                print("   Keine passenden Mails im Spam-Ordner")
            elif args.dry_run:
                print(f"   🔍 Dry-Run: {len(found)} Mail(s) würden verschoben")
            else:
                moved = restore_from_spam(account, found, NEWSLETTER_FOLDER)
                print(f"   ✅ {moved} nach '{NEWSLETTER_FOLDER}' verschoben")
        except Exception as e:  # ein gestörtes Konto soll die übrigen nicht blockieren
            print(f"   ❌ {e}")


if __name__ == "__main__":
    main()
