#!/usr/bin/env python3
"""
Meldet auf dem Mac, wenn der Filter oder ein Konto länger nicht durchläuft.

    python scripts/health_check.py          # prüfen, bei Ausfall melden
    python scripts/health_check.py --test   # Testmeldung anzeigen

Läuft als eigener Dienst neben dem Filter (make autostart). So kommt die Meldung
auch dann, wenn der Filter gar nicht mehr startet.
"""

import argparse
import json
import logging
import subprocess
import sys
from datetime import datetime, timedelta

from config import ALERT_AFTER, HEALTH_STATE_PATH, LEDGER_PATH, get_accounts
from constants import ALERT_REPEAT_HOURS
from learning import Ledger
from log_setup import setup_logging

# Konto → Zeitpunkte "seen" (Ausfall zuerst bemerkt) und "alerted" (gemeldet)
State = dict[str, dict[str, str]]

_NOTIFY_SCRIPT = """on run argv
display notification (item 2 of argv) with title (item 1 of argv) sound name "Basso"
end run"""


def find_outages(
    successes: dict[str, datetime | None], state: State, now: datetime
) -> tuple[list[str], State]:
    """(zu meldende Konten, neuer Zustand).

    Gemeldet wird erst bei der zweiten Prüfung in Folge. Nach dem Ruhezustand ist
    jedes Konto kurz überfällig, bis der Filter seinen Lauf nachgeholt hat.
    """
    alerts, new_state = [], {}
    for name, last in successes.items():
        if last and now - last < ALERT_AFTER:
            continue
        entry = state.get(name)
        if entry is None or (last and last > datetime.fromisoformat(entry["seen"])):
            new_state[name] = {"seen": now.isoformat()}
            continue
        new_state[name] = dict(entry)
        alerted = entry.get("alerted")
        repeat = timedelta(hours=ALERT_REPEAT_HOURS)
        if alerted is None or now - datetime.fromisoformat(alerted) >= repeat:
            alerts.append(name)
            new_state[name]["alerted"] = now.isoformat()
    return alerts, new_state


def notify(title: str, text: str) -> None:
    """Zeigt eine Mitteilung in macOS."""
    command = ["osascript", "-e", _NOTIFY_SCRIPT, title, text]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        logging.error(f"Mitteilung nicht möglich: {result.stderr.strip()}")


def _load_state() -> State:
    try:
        state: State = json.loads(HEALTH_STATE_PATH.read_text(encoding="utf-8"))
        return state
    except (OSError, json.JSONDecodeError):
        return {}


def _describe(name: str, last: datetime | None) -> str:
    return f"{name} (zuletzt {last:%d.%m. %H:%M})" if last else f"{name} (noch nie)"


def check() -> int:
    """Prüft alle Konten. Exit-Code 1, wenn ein Ausfall gemeldet wurde."""
    with Ledger.open(LEDGER_PATH) as ledger:
        successes = {acc["name"]: ledger.last_success(acc["name"]) for acc in get_accounts()}
    alerts, state = find_outages(successes, _load_state(), datetime.now())
    HEALTH_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    if not alerts:
        print("✅ Kein neuer Ausfall")
        return 0
    text = ", ".join(_describe(name, successes[name]) for name in alerts)
    title = "SpamGuard läuft nicht" if len(alerts) == len(successes) else "SpamGuard erreicht ein Konto nicht"
    logging.error(f"{title}: {text}")
    print(f"⚠️  {title}: {text}")
    notify(title, text)
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Ausfallmeldung")
    parser.add_argument("--test", action="store_true", help="Nur eine Testmeldung anzeigen")
    setup_logging()
    if parser.parse_args().test:
        notify("SpamGuard", "Testmeldung: So siehst du, wenn der Filter ausfällt.")
        return 0
    try:
        return check()
    except Exception as e:  # auch eine defekte Konfiguration soll auffallen
        logging.error(f"Überwachung fehlgeschlagen: {e}", exc_info=True)
        notify("SpamGuard: Überwachung gestört", str(e)[:150])
        return 1


if __name__ == "__main__":
    sys.exit(main())
