#!/usr/bin/env python3
"""Prüft LLM-Server und E-Mail-Konten, ohne Mails zu verändern."""

import sys

import llm_client
from config import NEWSLETTER_FOLDER, NEWSLETTER_ROUTING, get_accounts
from imap_utils import Account, imap_connection, resolve_folder, select_folder
from utils import ParsedMail

_SAMPLE = ParsedMail(
    "gewinn@lotto-auszahlung.top",
    "Sie haben 950.000 Euro gewonnen",
    "Zahlen Sie jetzt 49 Euro Gebühr per Gutscheinkarte, um Ihren Gewinn zu erhalten.",
)


def check_llm() -> bool:
    """Bewertet eine eindeutige Spam-Mail. Abgeschaltet gilt als in Ordnung."""
    if not llm_client.ENABLED:
        print("⏭️  LLM-Stufe ist abgeschaltet (llm.enabled: false)")
        return True
    verdict = llm_client.LLMStage().classify(_SAMPLE)
    if verdict is None:
        print(f"❌ Kein LLM-Server mit passendem Modell: {', '.join(llm_client.URLS)}")
        return False
    if not verdict.is_spam:
        print(f"❌ LLM antwortet, erkennt aber eindeutigen Spam nicht: {verdict.reason[:80]!r}")
        return False
    print("✅ LLM-Stufe erkennt die Testmail als Spam")
    return True


def check_account(account: Account) -> bool:
    """Anmeldung, Posteingang und Zielordner prüfen."""
    try:
        with imap_connection(account) as mail:
            select_folder(mail, "INBOX", readonly=True)
            wanted = [account["spam_folder"]]
            if NEWSLETTER_ROUTING == "folder":
                wanted.append(NEWSLETTER_FOLDER)
            found = {name: resolve_folder(mail, name) for name in wanted}
    except Exception as e:
        print(f"❌ {e}")
        if "gmail" in account["server"].lower():
            print("   Gmail benötigt ein App-Passwort: https://myaccount.google.com/apppasswords")
        return False
    for name, actual in found.items():
        print(f"✅ Ordner '{actual}'" if actual else f"❌ Ordner '{name}' fehlt")
    return all(found.values())


def main() -> int:
    results = [check_llm()]
    for account in get_accounts():
        print(f"\n📬 {account['name']}")
        results.append(check_account(account))
    print("\n" + ("✅ Alles in Ordnung" if all(results) else "❌ Mindestens eine Prüfung fehlgeschlagen"))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
