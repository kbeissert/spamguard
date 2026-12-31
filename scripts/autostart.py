#!/usr/bin/env python3
"""
Richtet den regelmäßigen Start des Filters über launchd ein (macOS).

    python scripts/autostart.py on      # einrichten und sofort starten
    python scripts/autostart.py off     # abschalten
    python scripts/autostart.py status

launchd startet zwei Dienste nach der Anmeldung und danach in festem Abstand: den
Filter (filter.interval_minutes) und die Ausfallmeldung (scripts/health_check.py).
Läufe, die in den Ruhezustand fallen, holt es beim Aufwachen einmal nach.
"""

import argparse
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from config import AUTOSTART_INTERVAL_MINUTES, LOG_PATH, PROJECT_ROOT
from constants import HEALTH_CHECK_INTERVAL_MINUTES

FILTER = "local.spamguard.filter"
HEALTH = "local.spamguard.health"
# Dienst → (Skript, Abstand in Minuten)
SERVICES = {
    FILTER: ("src/spam_filter.py", AUTOSTART_INTERVAL_MINUTES),
    HEALTH: ("scripts/health_check.py", HEALTH_CHECK_INTERVAL_MINUTES),
}
AGENTS_DIR = Path.home() / "Library" / "LaunchAgents"
DOMAIN = f"gui/{os.getuid()}"


def build_plist(label: str) -> dict[str, object]:
    """Dienstbeschreibung für launchd."""
    script, minutes = SERVICES[label]
    return {
        "Label": label,
        "ProgramArguments": [
            str(PROJECT_ROOT / ".venv" / "bin" / "python"),
            str(PROJECT_ROOT / script),
        ],
        "WorkingDirectory": str(PROJECT_ROOT),
        "RunAtLoad": True,
        "StartInterval": minutes * 60,
        "ProcessType": "Background",
        # Die Ausgabe steht schon im rotierenden Log. Hier landen nur Abstürze.
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": str(LOG_PATH.parent / "autostart_error.log"),
    }


def _launchctl(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, check=False)


def _plist_path(label: str) -> Path:
    return AGENTS_DIR / f"{label}.plist"


def turn_on() -> int:
    """Schreibt die Dienstbeschreibungen und lädt sie neu."""
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    for label in SERVICES:
        _launchctl("bootout", f"{DOMAIN}/{label}")  # schlägt fehl, wenn nichts geladen war
        path = _plist_path(label)
        path.write_bytes(plistlib.dumps(build_plist(label)))
        result = _launchctl("bootstrap", DOMAIN, str(path))
        if result.returncode:
            print(f"❌ {label} nicht eingerichtet: {result.stderr.strip()}")
            return 1
    print(f"✅ SpamGuard läuft jetzt automatisch alle {AUTOSTART_INTERVAL_MINUTES} Minuten")
    print("✅ Bei einem Ausfall erscheint eine Mitteilung")
    return 0


def turn_off() -> int:
    """Beendet die Dienste und entfernt ihre Beschreibungen."""
    for label in SERVICES:
        _launchctl("bootout", f"{DOMAIN}/{label}")
        _plist_path(label).unlink(missing_ok=True)
    print("✅ Autostart ist aus")
    return 0


def show_status() -> int:
    """Zeigt je Dienst Anzahl der Läufe und letzten Exit-Code."""
    running = True
    for label in SERVICES:
        result = _launchctl("print", f"{DOMAIN}/{label}")
        if result.returncode:
            print(f"⏸️  {label} ist aus. Einschalten: make autostart")
            running = False
            continue
        print(f"✅ {label} ist an")
        for line in map(str.strip, result.stdout.splitlines()):
            if line.startswith(("runs =", "last exit code =", "run interval =")):
                print(f"   {line}")
    return 0 if running else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Autostart des Filters (macOS)")
    parser.add_argument("action", choices=["on", "off", "status"])
    action = parser.parse_args().action
    return {"on": turn_on, "off": turn_off, "status": show_status}[action]()


if __name__ == "__main__":
    sys.exit(main())
