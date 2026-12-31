#!/usr/bin/env python3
"""
Verwaltet White- und Blacklist.

    python scripts/manage_lists.py whitelist add firma.de
    python scripts/manage_lists.py blacklist remove spam@bad.com
    python scripts/manage_lists.py whitelist show
"""

import argparse
import sys

import list_store
from config import LIST_FILES


def show(list_type: str) -> None:
    """Zeigt alle Einträge, getrennt nach Adressen und Domains."""
    entries = sorted(list_store.read_entries(list_type))
    print(f"\n📋 {list_type.upper()} ({len(entries)} Einträge)")
    for title, wanted in (("📧 Adressen", True), ("🌐 Domains", False)):
        group = [entry for entry in entries if ("@" in entry) is wanted]
        if group:
            print(f"\n{title} ({len(group)}):")
            print("\n".join(f"   • {entry}" for entry in group))
    print(f"\n📁 {LIST_FILES[list_type]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="White- und Blacklist verwalten")
    parser.add_argument("list_type", choices=list_store.LIST_TYPES)
    parser.add_argument("action", choices=["add", "remove", "show"])
    parser.add_argument("entry", nargs="?", help="Adresse oder Domain (bei add und remove)")
    args = parser.parse_args()

    if args.action == "show":
        show(args.list_type)
        return
    if not args.entry:
        parser.error(f"'{args.action}' benötigt eine Adresse oder Domain")

    if args.action == "add":
        try:
            changed = list_store.add_entry(args.list_type, args.entry)
        except ValueError as e:
            sys.exit(f"❌ {e}")
        print(f"✅ Hinzugefügt: {args.entry}" if changed else f"ℹ️  Schon vorhanden: {args.entry}")
    else:
        changed = list_store.remove_entry(args.list_type, args.entry)
        print(f"✅ Entfernt: {args.entry}" if changed else f"ℹ️  Nicht vorhanden: {args.entry}")


if __name__ == "__main__":
    main()
