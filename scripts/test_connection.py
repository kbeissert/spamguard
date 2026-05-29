#!/usr/bin/env python3
"""
Test-Modus: Verbindungstest für LLM-Provider und E-Mail-Accounts
Prüft alle Komponenten ohne E-Mails zu verarbeiten
"""

import imaplib
import sys

import requests

import llm_client
from config import EMAIL_ACCOUNTS
from constants import HTTP_STATUS_OK


def print_header(text):
    """Formatierte Überschrift"""
    print("\n" + "=" * 60)
    print(f"  {text}")
    print("=" * 60)


def print_test(name, success, details=""):
    """Formatierte Test-Ausgabe"""
    icon = "✅" if success else "❌"
    status = "OK" if success else "FEHLER"
    print(f"{icon} {name}: {status}")
    if details:
        print(f"   {details}")


def test_llm_connection():
    """Test 1: LLM-Provider-Verbindung"""
    _provider_label = "llama.cpp Server" if llm_client.PROVIDER == "llamacpp" else "Ollama"
    print_header(f"Test 1: {_provider_label}-Verbindung")

    try:
        response = requests.get(llm_client.TAGS_URL, timeout=llm_client.CHECK_TIMEOUT)
        if response.status_code == HTTP_STATUS_OK:
            print_test(f"{_provider_label} erreichbar", True, llm_client.BASE_URL)
            return True
        print_test(
            f"{_provider_label} erreichbar", False, f"Status Code: {response.status_code}"
        )
        _print_start_hint()
        return False
    except requests.ConnectionError:
        print_test(f"{_provider_label} erreichbar", False, "Verbindung fehlgeschlagen")
        _print_start_hint()
        return False
    except Exception as e:
        print_test(f"{_provider_label} erreichbar", False, str(e))
        return False


def _print_start_hint():
    if llm_client.PROVIDER == "llamacpp":
        print("\n💡 Lösung:")
        print("   - llama.cpp Server ist nicht gestartet")
        print("   - Starte: llama-server --host 0.0.0.0 --port 1234 --model <modell.gguf>")
        print("   - Details: docs/SETUP.md → Abschnitt 'llama.cpp einrichten'")
    else:
        print("\n💡 Lösung:")
        print("   - Ollama ist nicht gestartet")
        print("   - Starte in neuem Terminal: ollama serve")
        print("   - Oder installiere Ollama: brew install ollama")


def test_llm_model():
    """Test 2: LLM-Modell verfügbar"""
    _provider_label = "llama.cpp Server" if llm_client.PROVIDER == "llamacpp" else "Ollama"
    print_header(f"Test 2: LLM-Modell '{llm_client.MODEL}'")

    try:
        response = requests.get(llm_client.TAGS_URL, timeout=llm_client.CHECK_TIMEOUT)
        if response.status_code != HTTP_STATUS_OK:
            print_test("Modell-Liste abrufen", False, f"{_provider_label} antwortet nicht")
            return False

        data = response.json()

        if llm_client.PROVIDER == "llamacpp":
            models = data.get("data", [])
            model_names = [m["id"] for m in models]
        else:
            models = data.get("models", [])
            model_names = [m["name"] for m in models]

        model_found = any(
            llm_client.MODEL in name or name in llm_client.MODEL
            for name in model_names
        )

        if model_found:
            print_test(f"Modell '{llm_client.MODEL}' verfügbar", True)
            print(f"\n📋 Verfügbare Modelle ({len(models)}):")
            max_display_models = 5
            for name in model_names[:max_display_models]:
                print(f"   - {name}")
            if len(models) > max_display_models:
                print(f"   ... und {len(models) - max_display_models} weitere")
            return True

        print_test(f"Modell '{llm_client.MODEL}' verfügbar", False, "Nicht gefunden")
        print("\n💡 Lösung:")
        if llm_client.PROVIDER == "llamacpp":
            print(f"   - Starte den Server mit dem richtigen Modell")
            print(f"   - llama-server --model <pfad-zu-{llm_client.MODEL}>")
        else:
            print(f"   - Installiere Modell: ollama pull {llm_client.MODEL}")
        print("\n📋 Verfügbare Modelle:")
        for name in model_names[:10]:
            print(f"   - {name}")
        return False

    except Exception as e:
        print_test("Modell-Prüfung", False, str(e))
        return False


def test_email_accounts():
    """Test 3: E-Mail-Account-Verbindungen"""
    print_header(f"Test 3: E-Mail-Accounts ({len(EMAIL_ACCOUNTS)} konfiguriert)")

    all_success = True

    for idx, account in enumerate(EMAIL_ACCOUNTS, 1):
        print(f"\n📬 Account {idx}/{len(EMAIL_ACCOUNTS)}: {account['name']}")
        print(f"   User: {account['user']}")
        print(f"   Server: {account['server']}:{account['port']}")

        try:
            # IMAP-Verbindung
            mail = imaplib.IMAP4_SSL(account["server"], int(account["port"]), timeout=10)
            print_test("SSL-Verbindung", True)

            # Login
            mail.login(account["user"], account["password"])
            print_test("Login", True)

            # INBOX öffnen
            status, data = mail.select("INBOX")
            if status == "OK":
                msg_count = data[0].decode() if data[0] else "0"
                print_test("INBOX", True, f"{msg_count} Nachrichten")
            else:
                print_test("INBOX", False, "Konnte nicht geöffnet werden")
                all_success = False

            # Spam-Ordner prüfen
            try:
                status, data = mail.select(account["spam_folder"])
                if status == "OK":
                    print_test(f"Spam-Ordner '{account['spam_folder']}'", True)
                else:
                    print_test(
                        f"Spam-Ordner '{account['spam_folder']}'",
                        False,
                        "Nicht gefunden",
                    )
                    print("\n💡 Lösung:")
                    print(
                        f"   - Erstelle Ordner '{account['spam_folder']}' im E-Mail-Client"
                    )
                    print("   - Oder passe 'spam_folder' in accounts.yaml an")
                    all_success = False
            except Exception as e:
                print_test(f"Spam-Ordner '{account['spam_folder']}'", False, str(e))
                all_success = False

            mail.logout()

        except imaplib.IMAP4.error as e:
            print_test("IMAP-Verbindung", False, str(e))
            print("\n💡 Lösung:")
            print("   - Prüfe Benutzername und Passwort in accounts.yaml")
            if "gmail" in account["server"].lower():
                print("   - Gmail: Nutze App-Passwort (nicht normales Passwort!)")
                print("   - Erstelle unter: https://myaccount.google.com/apppasswords")
            print("   - Prüfe ob IMAP beim Provider aktiviert ist")
            all_success = False

        except Exception as e:
            print_test("Verbindung", False, str(e))
            print("\n💡 Lösung:")
            print(f"   - Prüfe Server-Adresse: {account['server']}")
            print(f"   - Prüfe Port: {account['port']}")
            print("   - Prüfe Internetverbindung")
            all_success = False

    return all_success


def main():
    """Hauptfunktion: Führe alle Tests aus"""
    _provider_label = "llama.cpp Server" if llm_client.PROVIDER == "llamacpp" else "Ollama"

    print("\n" + "🔍 " + "=" * 58)
    print("  IMAP Spam-Filter: Verbindungstest")
    print("=" * 60)
    print("\nDieser Test prüft alle Verbindungen ohne E-Mails zu verarbeiten.\n")

    results = {"llm": False, "model": False, "accounts": False}

    # Test 1: LLM-Provider
    results["llm"] = test_llm_connection()

    # Test 2: LLM-Modell (nur wenn Provider erreichbar)
    if results["llm"]:
        results["model"] = test_llm_model()
    else:
        print_header(f"Test 2: LLM-Modell '{llm_client.MODEL}'")
        print(f"⏭️  Übersprungen ({_provider_label} nicht erreichbar)")

    # Test 3: E-Mail-Accounts
    results["accounts"] = test_email_accounts()

    # Zusammenfassung
    print("\n" + "=" * 60)
    print("  Zusammenfassung")
    print("=" * 60)

    all_passed = all(results.values())

    print_test(f"{_provider_label}-Verbindung", results["llm"])
    print_test("LLM-Modell verfügbar", results["model"])
    print_test("E-Mail-Accounts", results["accounts"])

    print("\n" + "=" * 60)
    if all_passed:
        print("✅ Alle Tests erfolgreich!")
        print("   Du kannst jetzt das Spam-Filter-Script ausführen:")
        print("   python src/spam_filter.py")
    else:
        print("❌ Einige Tests sind fehlgeschlagen!")
        print("   Behebe die Probleme und führe den Test erneut aus:")
        print("   python test_connection.py")
    print("=" * 60 + "\n")

    # Exit Code
    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
