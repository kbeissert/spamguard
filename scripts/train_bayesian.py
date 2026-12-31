#!/usr/bin/env python3
"""
Trainiert das Modell aus data/training/{spam,ham,newsletter}/.

    python scripts/train_bayesian.py            # trainieren
    python scripts/train_bayesian.py --force    # auch ein schlechteres Modell übernehmen
    python scripts/train_bayesian.py --stats    # Verlauf der Qualität anzeigen
"""

import argparse
import sys
from typing import Any

import config
from log_setup import setup_logging
from run_lock import single_run
from training import METRIC_LABELS, read_history, train


def print_report(report: dict[str, Any]) -> None:
    """Zeigt Umfang und Qualität eines Trainings."""
    counts = report["counts"]
    rejected = "" if report.get("active", True) else "  (verworfen, das vorige Modell blieb aktiv)"
    print(f"\n📅 {report['last_trained']}{rejected}")
    print("   Beispiele: " + ", ".join(f"{name} {count}" for name, count in counts.items()))
    if report["ignored_auto_samples"]:
        print(f"   Ignoriert: {report['ignored_auto_samples']} ungeprüfte auto_*.eml")
    if report["metrics"] is None:
        print("   Qualität: nicht messbar, zu wenige verschiedene Absender")
        return
    print("   Qualität bei unbekannten Absendern:")
    for key, label in METRIC_LABELS.items():
        print(f"      {report['metrics'][key]:6.1%}  {label}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Modell trainieren")
    parser.add_argument("--stats", action="store_true", help="Verlauf anzeigen, nicht trainieren")
    parser.add_argument("--force", action="store_true", help="Auch ein schlechteres Modell übernehmen")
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
        with single_run(config.LOCK_PATH) as free:
            if not free:
                sys.exit("⏳ Der Filter läuft gerade. Bitte gleich noch einmal versuchen")
            report = train(force=args.force)
    except ValueError as e:
        sys.exit(f"❌ {e}. Beispiele holen: make export-spam && make export-ham")
    print_report(report)
    if report["losses"]:
        print("\n⚠️  Deutlich schlechter als das bisherige Modell, das deshalb aktiv bleibt:")
        for loss in report["losses"]:
            print(f"      {loss}")
        print("   Trotzdem übernehmen: make train FORCE=1")
    smallest = min(count for count in report["counts"].values() if count)
    if smallest < config.MIN_SAMPLES_WARNING:
        print(f"\n⚠️  Kleinste Kategorie hat {smallest} Beispiele, empfohlen: {config.MIN_SAMPLES_WARNING}+")


if __name__ == "__main__":
    main()
