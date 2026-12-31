#!/usr/bin/env python3
"""
Trainiert das Modell aus data/training/{spam,ham,newsletter}/.

    python scripts/train_bayesian.py            # trainieren
    python scripts/train_bayesian.py --stats    # Verlauf der Qualität anzeigen
"""

import argparse
import sys
from typing import Any

from config import MIN_SAMPLES_WARNING
from log_setup import setup_logging
from training import read_history, train

_METRIC_LABELS = {
    "ham_as_spam": "gute Mails fälschlich als Spam",
    "ham_as_newsletter": "gute Mails fälschlich als Newsletter",
    "newsletter_as_spam": "Newsletter fälschlich als Spam",
    "spam_found": "Spam erkannt",
    "newsletter_found": "Newsletter erkannt",
    "spam_precision": "Anteil echter Spam unter allen Spam-Urteilen",
}


def print_report(report: dict[str, Any]) -> None:
    """Zeigt Umfang und Qualität eines Trainings."""
    counts = report["counts"]
    print(f"\n📅 {report['last_trained']}")
    print("   Beispiele: " + ", ".join(f"{name} {count}" for name, count in counts.items()))
    if report["ignored_auto_samples"]:
        print(f"   Ignoriert: {report['ignored_auto_samples']} ungeprüfte auto_*.eml")
    if report["metrics"] is None:
        print("   Qualität: nicht messbar, zu wenige verschiedene Absender")
        return
    print("   Qualität bei unbekannten Absendern:")
    for key, label in _METRIC_LABELS.items():
        print(f"      {report['metrics'][key]:6.1%}  {label}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Modell trainieren")
    parser.add_argument("--stats", action="store_true", help="Verlauf anzeigen, nicht trainieren")
    args = parser.parse_args()

    if args.stats:
        history = read_history()
        if not history:
            print("Noch kein Training aufgezeichnet. Starten mit: make train")
        for report in history[-5:]:
            print_report(report)
        return

    setup_logging()
    print("🤖 Training läuft...")
    try:
        report = train()
    except ValueError as e:
        sys.exit(f"❌ {e}. Beispiele holen: make export-spam && make export-ham")
    print_report(report)
    smallest = min(count for count in report["counts"].values() if count)
    if smallest < MIN_SAMPLES_WARNING:
        print(f"\n⚠️  Kleinste Kategorie hat {smallest} Beispiele, empfohlen: {MIN_SAMPLES_WARNING}+")


if __name__ == "__main__":
    main()
