#!/usr/bin/env python3
"""
Real-data LLM Benchmark — testet lokale LLMs anhand echter Training-Emails.

Nutzt data/training/{spam,ham}/ statt synthetischer Test-Emails.
Bayesian-Filter scoret jede Mail und teilt sie in drei Gruppen:

  G1 – Unsicher (0.30–0.50)  → LLMs eigentliche Aufgabe      (60% Score-Gewicht)
  G2 – Klares HAM (<0.30)    → False-Positive-Rate           (30% Score-Gewicht)
  G3 – Klarer Spam (>0.80)   → Konfidenz-Check               (Report, kein Score)

Score = G1-Accuracy * 0.6 + HAM-Preservation * 0.3 + Speed-Score * 0.1
"""

import argparse
import csv
import datetime
import random
import sys
from pathlib import Path

import requests

import llm_client
from bayesian_filter import BayesianFilter, extract_features
from config import BAYESIAN_MODEL_PATH, BAYESIAN_VECTORIZER_PATH, PROJECT_ROOT, TRAINING_DIR
from constants import SPAM
from learning import LEGACY_PREFIX
from model_selector import select_models
from utils import ParsedMail, parse_mail

# ──────────────────────────────────────────────
# Konstanten
# ──────────────────────────────────────────────

RANDOM_SEED = 42
MAX_G1 = 30
MAX_G2 = 30
MAX_G3 = 15
# Fest statt aus settings.yaml, damit Läufe vergleichbar bleiben (docs/BENCHMARK.md)
UNSURE_MIN, UNSURE_MAX = 0.30, 0.50
CLEAR_SPAM = 0.80

BENCHMARK_DIR = PROJECT_ROOT / "benchmark"


def _query_llm(model: str, mail: ParsedMail, bayesian_hint: str) -> tuple[bool, str, str, float]:
    """(is_spam, Kategorie, Konfidenz, Sekunden) mit demselben Prompt wie im Betrieb."""
    prompt = llm_client.build_prompt(mail, bayesian_hint=bayesian_hint)
    try:
        reply = llm_client.chat(model, prompt, llm_client.system_prompt())
    except requests.Timeout:
        return False, "HAM", "", float(llm_client.INFERENCE_TIMEOUT)
    except requests.ConnectionError:
        sys.exit(f"\n❌ {llm_client.PROVIDER_LABEL} nicht erreichbar: {', '.join(llm_client.URLS)}")
    except requests.RequestException as e:
        print(f"\n⚠️  LLM-Fehler: {e}")
        return False, "HAM", "", 0.0
    verdict = llm_client.parse_verdict(reply.text)
    return verdict.is_spam, verdict.category, verdict.confidence, reply.seconds


# ──────────────────────────────────────────────
# Test-Gruppen aufbauen
# ──────────────────────────────────────────────

def _score_files(model: BayesianFilter, paths: list[Path], label: str) -> list[dict]:
    """Bewertet Mails mit dem Bayesian-Modell und behält die Reihenfolge bei."""
    mails = [parse_mail(path.read_bytes()) for path in paths]
    if not mails:
        return []
    rows = model.predict_many([extract_features(mail) for mail in mails])
    return [
        {"label": label, "score": row[SPAM], "mail": mail}
        for mail, row in zip(mails, rows, strict=True)
    ]


def build_test_groups(bf: BayesianFilter) -> dict[str, list[dict]]:
    """G1 = unsicher (0.30–0.50), G2 = klares HAM (<0.30), G3 = klarer Spam (>0.80).

    G1 wird balanciert (gleich viele Spam- und HAM-Samples) damit kein Trivial-Modell
    das 'sag immer HAM'-Muster ausnutzen kann.
    """
    rng = random.Random(RANDOM_SEED)

    # Selbst erzeugte Beispiele haben ungeprüfte Labels und würden das Ergebnis verfälschen
    spam_files = sorted(
        path for path in (TRAINING_DIR / "spam").glob("*.eml")
        if not path.name.startswith(LEGACY_PREFIX)
    )
    ham_files = sorted((TRAINING_DIR / "ham").glob("*.eml"))
    rng.shuffle(spam_files)
    rng.shuffle(ham_files)

    spam = _score_files(bf, spam_files, "SPAM")
    ham = _score_files(bf, ham_files, "HAM")
    uncertain_spam = [s for s in spam if UNSURE_MIN <= s["score"] <= UNSURE_MAX]
    uncertain_ham = [s for s in ham if UNSURE_MIN <= s["score"] <= UNSURE_MAX]
    g2 = [s for s in ham if s["score"] < UNSURE_MIN]
    g3 = [s for s in spam if s["score"] > CLEAR_SPAM]

    # Balance G1: equal spam and ham to prevent trivial "always HAM" advantage
    half = MAX_G1 // 2
    g1_spam = uncertain_spam[:half]
    g1_ham = uncertain_ham[:half]

    # If one side has fewer than half, fill remaining slots from the other
    if len(g1_spam) < half:
        extra = half - len(g1_spam)
        g1_ham = uncertain_ham[:half + extra]
    elif len(g1_ham) < half:
        extra = half - len(g1_ham)
        g1_spam = uncertain_spam[:half + extra]

    g1 = g1_spam + g1_ham
    rng.shuffle(g1)

    rng.shuffle(g2)

    return {
        "g1": g1,
        "g2": g2[:MAX_G2],
        "g3": g3[:MAX_G3],
    }


# ──────────────────────────────────────────────
# Modell testen
# ──────────────────────────────────────────────

def run_model(model: str, groups: dict[str, list[dict]], run_label: str = "") -> list[dict]:
    """Testet Modell auf allen Gruppen, gibt Ergebnisliste zurück."""
    results = []
    samples = (
        [{"group": "g1", **s} for s in groups["g1"]]
        + [{"group": "g2", **s} for s in groups["g2"]]
        + [{"group": "g3", **s} for s in groups["g3"]]
    )
    total = len(samples)
    group_labels = {"g1": "G1-Unsicher", "g2": "G2-HAM   ", "g3": "G3-Spam  "}

    for i, sample in enumerate(samples, 1):
        score = sample["score"]
        if UNSURE_MIN <= score <= UNSURE_MAX:
            hint = f"{score:.2f} (UNSICHER)"
        elif score > CLEAR_SPAM:
            hint = f"{score:.2f} (SPAM)"
        else:
            hint = f"{score:.2f}"

        is_spam, category, confidence, duration = _query_llm(model, sample["mail"], hint)

        predicted = "SPAM" if is_spam else "HAM"
        correct = predicted == sample["label"]

        results.append({
            "run_label": run_label,
            "model": model,
            "group": sample["group"],
            "label": sample["label"],
            "predicted": predicted,
            "category": category,
            "confidence": confidence,
            "correct": correct,
            "bayesian_score": round(score, 3),
            "duration_sec": round(duration, 2),
            "subject": sample["mail"].subject[:80],
        })

        mark = "✓" if correct else "✗"
        grp = group_labels[sample["group"]]
        subj = sample["mail"].subject[:35]
        print(
            f"\r  [{i:>3}/{total}] {grp}  {mark}  {category:<12} ({duration:.1f}s)  {subj:<35}",
            end="",
            flush=True,
        )

    print()
    return results


# ──────────────────────────────────────────────
# Score berechnen
# ──────────────────────────────────────────────

def calculate_scores(model: str, results: list[dict], run_label: str = "") -> dict:
    g1 = [r for r in results if r["group"] == "g1"]
    g2 = [r for r in results if r["group"] == "g2"]
    g3 = [r for r in results if r["group"] == "g3"]

    g1_acc = (sum(r["correct"] for r in g1) / len(g1) * 100) if g1 else 0.0
    ham_pres = (sum(r["correct"] for r in g2) / len(g2) * 100) if g2 else 0.0
    g3_acc = (sum(r["correct"] for r in g3) / len(g3) * 100) if g3 else 0.0

    fp_count = sum(1 for r in g2 if r["predicted"] == "SPAM")
    fn_count = sum(1 for r in g1 if r["label"] == "SPAM" and r["predicted"] == "HAM")

    valid_dur = [r["duration_sec"] for r in results if 0 < r["duration_sec"] < llm_client.INFERENCE_TIMEOUT]
    avg_sec = (sum(valid_dur) / len(valid_dur)) if valid_dur else 30.0

    # Speed score: 5s/mail = 10pts, 10s/mail = 5pts, 20s/mail = 2.5pts
    speed_score = min(10.0, 50.0 / max(avg_sec, 0.5))

    total_score = round(g1_acc * 0.6 + ham_pres * 0.3 + speed_score, 1)

    return {
        "run_label": run_label,
        "model": model,
        "g1_samples": len(g1),
        "g2_samples": len(g2),
        "g3_samples": len(g3),
        "g1_acc": round(g1_acc, 1),
        "ham_preservation": round(ham_pres, 1),
        "g3_acc": round(g3_acc, 1),
        "false_positives": fp_count,
        "false_negatives": fn_count,
        "avg_sec": round(avg_sec, 1),
        "speed_score": round(speed_score, 1),
        "score": total_score,
    }


# ──────────────────────────────────────────────
# Reporting
# ──────────────────────────────────────────────

def print_report(all_scores: list[dict]) -> None:
    print()
    print("=" * 70)
    print("  REAL-DATA LLM BENCHMARK — ERGEBNIS")
    print("=" * 70)
    print("  Score = G1-Acc×0.6  +  HAM-Preservation×0.3  +  Speed×0.1")
    print("  G1 = Bayesian-unsicher (0.30–0.50) | G2 = Klares HAM | G3 = Klarer Spam")

    # Zeige Label wenn vorhanden
    labels = {s["run_label"] for s in all_scores if s.get("run_label")}
    if labels:
        print(f"  Label: {', '.join(sorted(labels))}")
    print()

    ranked = sorted(all_scores, key=lambda x: x["score"], reverse=True)

    # Header
    print(
        f"  {'Rank':<4} {'Modell':<30} {'Score':>5} {'G1-Acc':>7} {'HAM-Pres':>9}"
        f" {'G3-Acc':>7} {'FP':>4} {'FN':>4} {'Avg/s':>6}"
    )
    print("  " + "-" * 80)

    for i, s in enumerate(ranked, 1):
        badge = " 🏆" if i == 1 else "   "
        print(
            f"  #{i:<3} {s['model']:<30} {s['score']:>5.1f}"
            f" {s['g1_acc']:>6.1f}%"
            f" {s['ham_preservation']:>8.1f}%"
            f" {s['g3_acc']:>6.1f}%"
            f" {s['false_positives']:>4}"
            f" {s['false_negatives']:>4}"
            f" {s['avg_sec']:>5.1f}s"
            f"{badge}"
        )

    print()
    if ranked:
        winner = ranked[0]
        print(f"  🏆 Bestes Modell: {winner['model']}")
        print(
            f"     Score: {winner['score']} | G1: {winner['g1_acc']}% | "
            f"HAM: {winner['ham_preservation']}% | G3: {winner['g3_acc']}%"
        )
        print(f"     False Positives: {winner['false_positives']} | False Negatives: {winner['false_negatives']}")
        if winner["false_positives"] > 0:
            print(f"     ⚠️  {winner['false_positives']} legitime Mail(s) fälschlich als Spam markiert!")
    print("=" * 70)


def save_results(all_results: list[dict], all_scores: list[dict]) -> None:
    BENCHMARK_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    # Detailed results CSV
    detail_path = BENCHMARK_DIR / f"real_details_{ts}.csv"
    fieldnames = ["run_label", "model", "group", "label", "predicted", "category", "confidence",
                  "correct", "bayesian_score", "duration_sec", "subject"]
    with open(detail_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_results)

    # Scores CSV
    scores_path = BENCHMARK_DIR / f"real_scores_{ts}.csv"
    score_fields = ["run_label", "model", "score", "g1_acc", "ham_preservation", "g3_acc",
                    "false_positives", "false_negatives", "avg_sec", "speed_score",
                    "g1_samples", "g2_samples", "g3_samples"]
    with open(scores_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=score_fields)
        writer.writeheader()
        writer.writerows(all_scores)

    print("\n  Ergebnisse gespeichert:")
    print(f"    {detail_path}")
    print(f"    {scores_path}")


# ──────────────────────────────────────────────
# main
# ──────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Real-data LLM Benchmark")
    parser.add_argument(
        "--model", action="append", dest="models", metavar="MODEL",
        help="LLM-Modell (mehrfach verwendbar für Vergleich)"
    )
    parser.add_argument(
        "--label", default="", metavar="LABEL",
        help="Bezeichnung für diesen Lauf, z.B. 'v1-original' oder 'v2-kein-hint' (landet in CSV)"
    )
    args = parser.parse_args()

    run_label = args.label
    models = args.models or select_models()
    if not models:
        sys.exit("Kein Modell ausgewählt. Direkt angeben mit: --model <name>")

    bf = BayesianFilter(BAYESIAN_MODEL_PATH, BAYESIAN_VECTORIZER_PATH)
    if not bf.load():
        sys.exit("❌ Kein trainiertes Modell. Führe zuerst 'make train' aus.")

    # Test-Gruppen aufbauen
    print("📊 Analysiere Training-Daten...")
    groups = build_test_groups(bf)
    g1, g2, g3 = groups["g1"], groups["g2"], groups["g3"]

    if not g1 and not g2:
        print("❌ Keine Test-Samples gefunden. Prüfe data/training/{spam,ham}/")
        sys.exit(1)

    g1_spam_cnt = sum(1 for s in g1 if s["label"] == "SPAM")
    g1_ham_cnt = sum(1 for s in g1 if s["label"] == "HAM")
    print(f"   G1 (unsicher 0.30–0.50): {len(g1):>3} Mails ({g1_spam_cnt} Spam + {g1_ham_cnt} HAM)")
    print(f"   G2 (klares HAM <0.30):   {len(g2):>3} Mails")
    print(f"   G3 (klarer Spam >0.80):  {len(g3):>3} Mails")
    total_mails = len(g1) + len(g2) + len(g3)
    print(f"   Gesamt: {total_mails} Mails pro Modell")

    if len(g1) < 5:
        print("⚠️  Sehr wenige unsichere Samples (G1 < 5) — trainiere mehr Daten für aussagekräftige Ergebnisse")

    if run_label:
        print(f"   Label: '{run_label}'")

    # Modelle testen
    all_results: list[dict] = []
    all_scores: list[dict] = []

    for model in models:
        print(f"\n🤖 Teste Modell: {model}")
        results = run_model(model, groups, run_label)
        scores = calculate_scores(model, results, run_label)

        all_results.extend(results)
        all_scores.append(scores)

        print(
            f"   Score: {scores['score']:.1f} | "
            f"G1: {scores['g1_acc']:.1f}% | "
            f"HAM-Pres: {scores['ham_preservation']:.1f}% | "
            f"G3: {scores['g3_acc']:.1f}% | "
            f"FP: {scores['false_positives']} | "
            f"FN: {scores['false_negatives']}"
        )

    print_report(all_scores)
    save_results(all_results, all_scores)


if __name__ == "__main__":
    main()
