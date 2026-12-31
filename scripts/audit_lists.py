#!/usr/bin/env python3
"""
Listen Audit - Interaktive Verwaltung von Whitelist und Blacklist

Zeigt alle Einträge nummeriert an und erlaubt pro Eintrag:
  - Entfernen aus der Liste
  - Auf die andere Liste verschieben
  - Mails direkt aus dem Spam-Ordner zurückholen (Unspam)

Usage:
    python audit_lists.py              # Fragt welche Liste
    python audit_lists.py --whitelist  # Direkt Whitelist
    python audit_lists.py --blacklist  # Direkt Blacklist
"""

import argparse

from config import get_accounts
from imap_utils import find_in_spam, restore_from_spam
from list_store import add_entry, matches_entry, read_entries, remove_entry
from log_setup import setup_logging

SEP = "═" * 56


def _restore_from_spam(entry: str) -> int:
    """Holt alle Mails eines Eintrags aus allen Spam-Ordnern zurück."""
    total = 0
    for account in get_accounts():
        try:
            if found := find_in_spam(account, lambda sender: matches_entry(sender, entry)):
                total += restore_from_spam(account, found, "INBOX")
        except Exception as e:  # ein gestörtes Konto soll die übrigen nicht blockieren
            print(f"     ❌  Fehler ({account['name']}): {e}")
    return total


# ---------------------------------------------------------------------------
# Nummerierte Eintrags-Liste
# ---------------------------------------------------------------------------

def _build_numbered(list_type: str) -> list[tuple[int, str, str]]:
    """Gibt [(nr, entry, 'email'|'domain')] zurück."""
    entries = read_entries(list_type)
    emails = sorted(e for e in entries if "@" in e)
    domains = sorted(e for e in entries if "@" not in e)
    result = []
    for e in emails:
        result.append((len(result) + 1, e, "email"))
    for d in domains:
        result.append((len(result) + 1, d, "domain"))
    return result


def _print_list(entries: list[tuple[int, str, str]], list_type: str) -> None:
    label = "📋 WHITELIST" if list_type == "whitelist" else "🚫 BLACKLIST"
    print(f"\n{SEP}")
    print(f"  {label}  ({len(entries)} Einträge)")
    print(SEP)

    emails = [(n, e) for n, e, t in entries if t == "email"]
    domains = [(n, d) for n, d, t in entries if t == "domain"]

    if emails:
        print(f"\n  📧  E-Mail-Adressen ({len(emails)}):")
        for n, e in emails:
            print(f"    {n:>3}.  {e}")
    if domains:
        print(f"\n  🌐  Domains ({len(domains)}):")
        for n, d in domains:
            print(f"    {n:>3}.  {d}")

    print(f"\n{SEP}\n")


# ---------------------------------------------------------------------------
# Interaktives Menü pro Eintrag
# ---------------------------------------------------------------------------

def _handle_entry(entry: str, list_type: str) -> str:
    """Zeigt Aktionsmenü für einen Eintrag. Gibt 'continue' oder 'quit' zurück."""
    other = "blacklist" if list_type == "whitelist" else "whitelist"
    other_label = "Blacklist" if list_type == "whitelist" else "Whitelist"
    move_key = "b" if list_type == "whitelist" else "w"

    print(f"\n  ┌{'─' * 50}┐")
    print(f"  │  {entry:<48}  │")
    print(f"  └{'─' * 50}┘")

    print("\n  [R]  Entfernen")
    print(f"  [{move_key.upper()}]  Zur {other_label} verschieben")
    if list_type == "whitelist":
        print("  [U]  Unspam: Mails aus Spam-Ordner zurückholen")
    print("  [S]  Überspringen")
    print("  [Q]  Audit beenden")
    print()

    while True:
        choice = input("  Aktion: ").strip().lower()

        if choice == "s":
            return "continue"

        if choice == "q":
            return "quit"

        if choice == "r":
            remove_entry(list_type, entry)
            print(f"\n  ✅  Entfernt: {entry}")
            return "continue"

        if choice == move_key:
            remove_entry(list_type, entry)
            add_entry(other, entry)
            print(f"\n  ✅  Verschoben nach {other_label}: {entry}")
            return "continue"

        if choice == "u" and list_type == "whitelist":
            print(f"\n  ♻️   Suche Mails von {entry} in allen Spam-Ordnern...")
            count = _restore_from_spam(entry)
            if count:
                print(f"\n  ✅  {count} E-Mail(s) zurückgeholt")
            else:
                print(f"  ℹ️   Keine Mails von {entry} im Spam-Ordner gefunden")
            return "continue"

        valid = "R / B / U / S / Q" if list_type == "whitelist" else "R / W / S / Q"
        print(f"  ❓  Ungültige Eingabe — bitte {valid}:")


# ---------------------------------------------------------------------------
# Auswahl-Loop für eine Liste
# ---------------------------------------------------------------------------

def _audit_list(list_type: str) -> None:
    entries = _build_numbered(list_type)
    if not entries:
        label = "Whitelist" if list_type == "whitelist" else "Blacklist"
        print(f"\n  ℹ️   {label} ist leer.\n")
        return

    _print_list(entries, list_type)

    print("  Eintrag auswählen:")
    print("  • Nummer eingeben (z.B.  3 )")
    print("  • Bereich eingeben (z.B.  1-5 )")
    print("  • [A] Alle der Reihe nach durchgehen")
    print("  • [Q] Beenden")

    while True:
        # Liste nach jeder Aktion neu aufbauen
        entries = _build_numbered(list_type)
        if not entries:
            print("\n  ✅  Liste ist jetzt leer.\n")
            break

        print()
        raw = input("  Auswahl: ").strip().lower()

        if raw in ("q", "quit"):
            return
        selected = _parse_selection(raw, entries)
        if not selected:
            print("  ❌  Bitte Nummer, Bereich (1-5), A oder Q eingeben.")
            continue
        for entry in selected:
            # Eintrag könnte zwischenzeitlich entfernt worden sein
            if entry in read_entries(list_type) and _handle_entry(entry, list_type) == "quit":
                return
        if len(selected) > 1 and (remaining := _build_numbered(list_type)):
            _print_list(remaining, list_type)


def _parse_selection(raw: str, entries: list[tuple[int, str, str]]) -> list[str]:
    """Übersetzt 'a', '3' oder '1-5' in Einträge. Leer bei ungültiger Eingabe."""
    if raw in ("a", "alle"):
        return [entry for _, entry, _ in entries]
    first, _, last = raw.partition("-")
    try:
        start, end = int(first), int(last or first)
    except ValueError:
        return []
    return [entry for number, entry, _ in entries if start <= number <= end]


# ---------------------------------------------------------------------------
# Listenauswahl
# ---------------------------------------------------------------------------

def _select_list() -> str:
    wl = len(read_entries("whitelist"))
    bl = len(read_entries("blacklist"))
    print("\n  Welche Liste prüfen?")
    print(f"  [W]  Whitelist  ({wl} Einträge)")
    print(f"  [B]  Blacklist  ({bl} Einträge)")
    print("  [A]  Beide")
    print()
    while True:
        choice = input("  Auswahl: ").strip().lower()
        if choice in ("w", "whitelist"):
            return "whitelist"
        if choice in ("b", "blacklist"):
            return "blacklist"
        if choice in ("a", "alle", "both"):
            return "both"
        print("  ❓  Bitte W, B oder A eingeben.")


# ---------------------------------------------------------------------------
# Einstiegspunkt
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Interaktiver Audit für Whitelist und Blacklist"
    )
    parser.add_argument("--whitelist", action="store_true", help="Direkt Whitelist auditieren")
    parser.add_argument("--blacklist", action="store_true", help="Direkt Blacklist auditieren")
    args = parser.parse_args()
    setup_logging()

    print("\n╔" + "═" * 54 + "╗")
    print("║" + "  Spam Guard — Listen Audit".center(54) + "║")
    print("╚" + "═" * 54 + "╝")

    if args.whitelist:
        list_type = "whitelist"
    elif args.blacklist:
        list_type = "blacklist"
    else:
        list_type = _select_list()

    if list_type == "both":
        _audit_list("whitelist")
        _audit_list("blacklist")
    else:
        _audit_list(list_type)

    print("  ✅  Audit abgeschlossen.\n")


if __name__ == "__main__":
    main()
