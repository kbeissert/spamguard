#!/usr/bin/env python3
"""
Synthetischer Benchmark: testet LLM-Modelle auf benchmark/test_emails.yaml.

    python scripts/benchmark/spam_benchmark.py                 # Modell interaktiv wählen
    python scripts/benchmark/spam_benchmark.py --model NAME --quick
"""

import argparse
import datetime
import os
import sys

import pandas as pd
import requests
import yaml

import llm_client
from config import PROJECT_ROOT
from constants import LLM_NUM_PREDICT_THINKING, LLM_THINKING_TIMEOUT
from model_selector import select_models
from utils import ParsedMail

BENCHMARK_DIR = str(PROJECT_ROOT / "benchmark")
MIN_ACCURACY_FOR_SPEED_BADGE = 80.0


def load_test_emails(filepath: str) -> pd.DataFrame:
    """Lädt Testmails aus einer YAML-Datei (Schlüssel 'emails')."""
    with open(filepath, encoding="utf-8") as f:
        emails = pd.DataFrame(yaml.safe_load(f)["emails"]).rename(columns={"id": "email_id"})
    for column in ("sender", "difficulty"):
        if column not in emails.columns:
            emails[column] = ""
    return emails.fillna("")


def classify(model: str, mail: ParsedMail, use_thinking: bool) -> tuple[str, float, int, str]:
    """(Urteil, Millisekunden, Tokens, Konfidenz) mit demselben Prompt wie im Betrieb."""
    limits = (
        {"num_predict": LLM_NUM_PREDICT_THINKING, "timeout": LLM_THINKING_TIMEOUT}
        if use_thinking
        else {}
    )
    try:
        reply = llm_client.chat(
            model,
            llm_client.build_prompt(mail),
            llm_client.system_prompt(),
            think=use_thinking,
            **limits,
        )
    except requests.Timeout:
        return "TIMEOUT", -1, 0, ""
    except requests.RequestException as e:
        print(f"\n⚠️  LLM-Fehler: {e}")
        return "ERROR", -1, 0, ""
    if reply.truncated:
        print(f"\n⚠️  {model}: Token-Limit erreicht, Antwort evtl. unvollständig")
    verdict = llm_client.parse_verdict(reply.text)
    # Die Testdaten kennen nur SPAM und HAM, Werbung zählt dort als SPAM
    prediction = "HAM" if verdict.category == "HAM" else "SPAM"
    return prediction, reply.seconds * 1000, reply.tokens, verdict.confidence


def run_model(
    model: str, emails: pd.DataFrame, use_thinking: bool = False
) -> list[dict]:
    """
    Tests a single model against the dataframe of emails.
    """
    results = []
    total = len(emails)
    correct_count = 0

    # Progress bar simulation
    sys.stdout.write(f"Testing {model} (Thinking: {use_thinking})... [")
    sys.stdout.flush()

    for i, row in emails.iterrows():
        mail = ParsedMail(row["sender"], row["subject"], row["content"])
        prediction, duration, tokens, confidence = classify(model, mail, use_thinking)

        is_correct = prediction == row["category"]
        if is_correct:
            correct_count += 1

        result = {
            "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "model": model,
            "email_id": row["email_id"],
            "difficulty": row["difficulty"],
            "expected": row["category"],
            "predicted": prediction,
            "correct": is_correct,
            "response_time_ms": round(duration, 2),
            "response_tokens": tokens,
            "confidence": confidence,
        }
        results.append(result)

        # Update progress bar
        progress = int((i + 1) / total * 20)
        sys.stdout.write(
            "\r"
            + f"Testing {model} (Thinking: {use_thinking})... [{'█' * progress}{' ' * (20 - progress)}] {i + 1}/{total}"
        )
        sys.stdout.flush()

    accuracy = (correct_count / total) * 100
    sys.stdout.write(f" ({accuracy:.1f}% accuracy)\n")

    return results


def calculate_score(model_results: pd.DataFrame, total_emails: int) -> dict:
    """
    Calculates the aggregated score for a model.
    """
    # Filter out errors/timeouts for average calculation
    valid_results = model_results[model_results["response_time_ms"] > 0]

    correct = model_results["correct"].sum()
    accuracy_pct = (correct / total_emails) * 100

    avg_response_ms = (
        valid_results["response_time_ms"].mean() if not valid_results.empty else 0
    )
    total_tokens = model_results["response_tokens"].sum()

    # Calculate TPS (Tokens Per Second)
    # Sum of all tokens / Sum of all durations (in seconds)
    total_duration_sec = valid_results["response_time_ms"].sum() / 1000
    avg_tps = (total_tokens / total_duration_sec) if total_duration_sec > 0 else 0

    false_positives = len(
        model_results[
            (model_results["expected"] == "HAM")
            & (model_results["predicted"] == "SPAM")
        ]
    )
    false_negatives = len(
        model_results[
            (model_results["expected"] == "SPAM")
            & (model_results["predicted"] == "HAM")
        ]
    )

    # Score Calculation (Weighted Model - Adjusted for Spam Filter priorities)
    # Priority: Accuracy is King. Speed is secondary for background tasks.

    # 1. Accuracy (90% weight)
    #    - 100% accuracy = 90 points
    accuracy_score = accuracy_pct * 0.9

    # 2. Speed/TPS (10% weight)
    #    - Target: 100 TPS = 10 points (capped)
    #    - Formula: (TPS / 100) * 10
    speed_score = min(10, (avg_tps / 100) * 10)

    final_score = accuracy_score + speed_score

    return {
        "model": model_results["model"].iloc[0],
        "total_emails": total_emails,
        "correct": correct,
        "accuracy_pct": round(accuracy_pct, 2),
        "avg_response_ms": round(avg_response_ms, 2),
        "avg_tps": round(avg_tps, 2),
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "total_tokens": total_tokens,
        "score": round(final_score, 2),
    }


def assign_badges(df: pd.DataFrame) -> pd.DataFrame:
    """
    Assigns badges (Rating) to models based on their performance relative to others.
    Badges:
    - 🏆 Allround-Bester (Highest Score)
    - 🎯 Präzisions-Bester (Highest Accuracy)
    - ⚡ Geschwindigkeits-Bester (Highest TPS with Accuracy >= 80%)
    """
    if df.empty:
        return df

    # Initialize rating column
    df["rating"] = ""

    # Use a dictionary to collect badges per index to ensure clean formatting
    badge_map = {idx: [] for idx in df.index}

    # 1. Allround-Bester (Highest Score) – alle Modelle mit dem gleichen Höchstpunktestand erhalten das Badge
    max_score = df["score"].max()
    for idx in df[df["score"] == max_score].index:
        badge_map[idx].append("🏆Allround")

    # 2. Präzisions-Bester (Highest Accuracy) – Gleichstand: höherer Score gewinnt
    best_acc_idx = df.sort_values(
        by=["accuracy_pct", "score"], ascending=[False, False]
    ).index[0]
    badge_map[best_acc_idx].append("🎯Präzision")

    # 3. Geschwindigkeits-Bester (Highest TPS with Acc >= 80%)
    df["avg_tps"] = pd.to_numeric(df["avg_tps"], errors="coerce").fillna(0)

    decent_models = df[df["accuracy_pct"] >= MIN_ACCURACY_FOR_SPEED_BADGE]
    if not decent_models.empty:
        max_tps = decent_models["avg_tps"].max()
        for idx in decent_models[decent_models["avg_tps"] == max_tps].index:
            badge_map[idx].append("⚡Speed")

    # Join badges with a single space
    for idx, badges in badge_map.items():
        df.at[idx, "rating"] = " ".join(badges)

    return df


def generate_recommendation(scores_df: pd.DataFrame, output_path: str):
    """
    Generates the recommendation text file with detailed insights.
    """
    if scores_df.empty:
        return

    # Sort by Score (Weighted) for the main list
    scores_df = scores_df.sort_values(by="score", ascending=False).reset_index(
        drop=True
    )

    # Assign badges dynamically (now called rating)
    scores_df = assign_badges(scores_df)

    best_overall = scores_df.iloc[0]

    # Path to the detailed results CSV (same directory as recommendation.txt)
    output_dir = os.path.dirname(output_path)
    detailed_csv_path = os.path.join(output_dir, "detailed_results.csv")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("=== SPAM DETECTION BENCHMARK RESULTS ===\n")
        f.write(f"Date: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Test Emails: {best_overall['total_emails']}\n\n")

        # --- 1. THE VERDICT ---
        f.write(f"🏆 OVERALL WINNER: {best_overall['model']}\n")
        f.write(f"   Rating:   {best_overall['rating']}\n")
        f.write(f"   Score:    {best_overall['score']}/100\n")
        f.write(f"   Accuracy: {best_overall['accuracy_pct']}%\n")
        f.write(
            f"   Speed:    {best_overall['avg_response_ms'] / 1000:.2f}s per mail ({best_overall['avg_tps']:.1f} tps)\n"
        )

        # Category breakdown for the winner
        generate_category_breakdown(detailed_csv_path, best_overall["model"], f)

        f.write("\n")

        # --- 2. DETAILED LEADERBOARD ---
        f.write("📊 LEADERBOARD (Sorted by Weighted Score):\n")
        # Header
        header = f"{'Rank':<4} | {'Model':<25} | {'Score':<6} | {'Acc %':<6} | {'TPS':<6} | {'Rating'}"
        f.write(header + "\n")
        f.write("-" * 80 + "\n")

        for i, row in scores_df.iterrows():
            rank = f"#{i + 1}"
            rating = row["rating"].strip()
            f.write(
                f"{rank:<4} | {row['model']:<25} | {row['score']:<6} | {row['accuracy_pct']:<6} | "
                f"{row['avg_tps']:<6.1f} | {rating}\n"
            )

        # Per-model category breakdown for all remaining models
        if len(scores_df) > 1:
            f.write("\n")
            f.write("📂 KATEGORIEN-DETAIL (alle Modelle):\n")
            f.write("=" * 80 + "\n")
            for _, row in scores_df.iterrows():
                f.write(f"\n  Modell: {row['model']} (Score {row['score']}, Acc {row['accuracy_pct']}%)\n")
                generate_category_breakdown(detailed_csv_path, row["model"], f)
                f.write("\n" + "-" * 80 + "\n")

        f.write("\n")
        f.write("ℹ️  Rating Key:\n")
        f.write("    🏆 Allround: Highest Weighted Score\n")
        f.write("    🎯 Präzision: Highest Accuracy\n")
        f.write("    ⚡ Speed: Highest TPS (with >80% Accuracy)\n")


def generate_category_breakdown(detailed_csv_path: str, model: str, output_file) -> None:
    """
    Writes a per-difficulty and per-category breakdown for a model to output_file.
    """
    try:
        df = pd.read_csv(detailed_csv_path)
    except Exception:
        return

    df_model = df[df["model"] == model].copy()
    if df_model.empty or "difficulty" not in df_model.columns:
        return

    output_file.write("\n📂 KATEGORIE-AUSWERTUNG:\n")
    output_file.write(f"   {'Kategorie':<25} {'Korrekt':>7} {'Gesamt':>7} {'Quote':>7}\n")
    output_file.write("   " + "-" * 46 + "\n")

    for (difficulty, expected), grp in df_model.groupby(["difficulty", "expected"], sort=True):
        label = f"{difficulty.upper()} {expected}"
        correct = grp["correct"].sum()
        total_grp = len(grp)
        pct = (correct / total_grp * 100) if total_grp else 0
        output_file.write(f"   {label:<25} {correct:>7} {total_grp:>7} {pct:>6.1f}%\n")

    # False-Positive / False-Negative detail
    fp = df_model[(df_model["expected"] == "HAM") & (df_model["predicted"] == "SPAM")]
    fn = df_model[(df_model["expected"] == "SPAM") & (df_model["predicted"] == "HAM")]

    if not fp.empty or not fn.empty:
        output_file.write("\n   Fehlklassifikationen:\n")
        for _, row in fp.iterrows():
            output_file.write(f"   ❌ FP (HAM→SPAM) ID {int(row['email_id'])}\n")
        for _, row in fn.iterrows():
            output_file.write(f"   ❌ FN (SPAM→HAM) ID {int(row['email_id'])}\n")


def _run_benchmark_for_models(models_to_test, emails_df):
    """Runs the benchmark for the specified models."""
    all_detailed_results = []
    model_scores = []

    print("")

    for model in models_to_test:
        # Determine test configurations based on reasoning support
        test_configs = []

        if llm_client.supports_thinking(model):
            test_configs.append({"thinking": True, "label": f"{model} (Thinking:on)"})
            test_configs.append({"thinking": False, "label": f"{model} (Thinking:off)"})
        else:
            test_configs.append({"thinking": False, "label": model})

        for config in test_configs:
            display_model_name = config["label"]
            use_thinking = config["thinking"]

            model_results = run_model(model, emails_df, use_thinking)

            # Update model name in results
            for res in model_results:
                res["model"] = display_model_name

            all_detailed_results.extend(model_results)

            # Calculate score for this model configuration
            df_results = pd.DataFrame(model_results)
            score_data = calculate_score(df_results, len(emails_df))
            model_scores.append(score_data)

    return all_detailed_results, model_scores


def _save_results(output_dir, all_detailed_results, model_scores):
    """Saves the benchmark results to CSV files."""
    # Save Detailed Results
    detailed_csv_path = os.path.join(output_dir, "detailed_results.csv")
    new_detailed_df = pd.DataFrame(all_detailed_results)

    if os.path.exists(detailed_csv_path):
        existing_detailed = pd.read_csv(detailed_csv_path)
        # Remove old entries for the tested models to avoid duplicates if re-testing
        tested_labels = [res["model"] for res in all_detailed_results]
        existing_detailed = existing_detailed[
            ~existing_detailed["model"].isin(tested_labels)
        ]
        final_detailed_df = pd.concat(
            [existing_detailed, new_detailed_df], ignore_index=True
        )
    else:
        final_detailed_df = new_detailed_df

    final_detailed_df.to_csv(detailed_csv_path, index=False)

    # Save Model Scores (Persistent Leaderboard)
    scores_csv_path = os.path.join(output_dir, "model_scores.csv")
    new_scores_df = pd.DataFrame(model_scores)

    if os.path.exists(scores_csv_path):
        existing_scores = pd.read_csv(scores_csv_path)
        # Remove old entries for the tested models (overwrite logic)
        tested_labels = [score["model"] for score in model_scores]
        existing_scores = existing_scores[~existing_scores["model"].isin(tested_labels)]
        final_scores_df = pd.concat([existing_scores, new_scores_df], ignore_index=True)
    else:
        final_scores_df = new_scores_df

    # assign_badges() setzt die Spalte 'rating' für die gesamte Rangliste neu
    final_scores_df = assign_badges(final_scores_df)

    # Sort by Score (descending)
    final_scores_df = final_scores_df.sort_values(
        by="score", ascending=False
    ).reset_index(drop=True)
    final_scores_df.to_csv(scores_csv_path, index=False)

    return final_scores_df


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthetischer LLM-Benchmark")
    parser.add_argument("--model", help="Nur dieses Modell testen")
    parser.add_argument("--quick", action="store_true", help="Nur 5 Mails")
    parser.add_argument("--input", help="Eigene Testdaten (YAML)")
    parser.add_argument("--output", default=BENCHMARK_DIR, help="Ausgabeverzeichnis")
    args = parser.parse_args()

    models = [args.model] if args.model else select_models()
    if not models:
        sys.exit("Kein Modell ausgewählt.")

    os.makedirs(args.output, exist_ok=True)
    emails = load_test_emails(args.input or os.path.join(BENCHMARK_DIR, "test_emails.yaml"))
    if args.quick:
        emails = emails.head(5)
    print(f"🔍 Benchmark: {len(models)} Modell(e), {len(emails)} Mails")

    details, scores = _run_benchmark_for_models(models, emails)
    ranking = _save_results(args.output, details, scores)
    generate_recommendation(ranking, os.path.join(args.output, "recommendation.txt"))

    winner = ranking.iloc[0]
    print(f"\n✅ Ergebnisse in {args.output}/")
    print(f"🏆 {winner['model']}: Score {winner['score']}, {winner['accuracy_pct']}% korrekt")
    speed = ranking[ranking["rating"].str.contains("⚡", na=False)]
    if not speed.empty and speed.iloc[0]["model"] != winner["model"]:
        fastest = speed.iloc[0]
        print(f"⚡ Schneller: {fastest['model']} ({fastest['avg_tps']:.0f} Tokens/s, {fastest['accuracy_pct']}%)")


if __name__ == "__main__":
    main()
