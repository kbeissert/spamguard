"""
Training und Qualitätsmessung des Modells.

Jedes Training misst die Qualität mit Mails von Absender-Domains, die das Modell
in der jeweiligen Runde nicht kennt. Die Werte landen in metrics_history.jsonl.
Daran lässt sich ablesen, ob der Filter tatsächlich besser wird.
"""

import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.model_selection import StratifiedGroupKFold

import config
from bayesian_filter import BayesianFilter, decide, extract_features
from constants import CATEGORIES, CORRECTION_WEIGHT, HAM, NEWSLETTER, SPAM
from learning import CORRECTION_PREFIX, LEGACY_PREFIX
from utils import parse_mail

_EVALUATION_FOLDS = 5


@dataclass
class TrainingSet:
    """Merkmalstexte mit Labels, Absender-Domains und Gewichten."""

    texts: list[str] = field(default_factory=list)
    labels: list[int] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)
    weights: list[float] = field(default_factory=list)
    ignored: int = 0

    def counts(self) -> dict[str, int]:
        """Anzahl Beispiele je Kategorie."""
        counter = Counter(self.labels)
        return {name: counter[index] for index, name in enumerate(CATEGORIES)}


def load_training_set() -> TrainingSet:
    """Liest alle Beispiele aus spam/, ham/ und newsletter/.

    Dateien mit dem Präfix auto_ werden übergangen: Das sind ungeprüfte Urteile
    des Filters über sich selbst (Versionen bis v0.6.0).
    """
    samples = TrainingSet()
    for label, name in enumerate(CATEGORIES):
        for path in sorted((config.TRAINING_DIR / name.lower()).glob("*.eml")):
            if path.name.startswith(LEGACY_PREFIX):
                samples.ignored += 1
                continue
            try:
                mail = parse_mail(path.read_bytes())
            except Exception as e:  # eine defekte Datei darf das Training nicht stoppen
                logging.warning(f"Beispiel übersprungen ({path.name}): {e}")
                continue
            samples.texts.append(extract_features(mail))
            samples.labels.append(label)
            samples.domains.append(mail.sender.rpartition("@")[2] or path.name)
            is_correction = path.name.startswith(CORRECTION_PREFIX)
            samples.weights.append(CORRECTION_WEIGHT if is_correction else 1.0)
    return samples


def _cv_folds(labels: list[int]) -> int:
    smallest = min(Counter(labels).values())
    return min(config.CV_FOLDS_MAX, max(config.CV_FOLDS_MIN, smallest // 5))


def _new_model() -> BayesianFilter:
    return BayesianFilter(
        config.BAYESIAN_MODEL_PATH, config.BAYESIAN_VECTORIZER_PATH, config.MAX_FEATURES
    )


def evaluate(samples: TrainingSet) -> dict[str, float] | None:
    """Kreuzvalidierung nach Absender-Domain. None bei zu wenigen Domains."""
    pairs = set(zip(samples.labels, samples.domains, strict=True))
    domains_per_label = Counter(label for label, _ in pairs)
    if len(domains_per_label) < 2 or min(domains_per_label.values()) < _EVALUATION_FOLDS:
        return None

    texts, labels = np.array(samples.texts, dtype=object), np.array(samples.labels)
    weights = np.array(samples.weights)
    verdicts = np.empty(len(labels), dtype=object)
    folds = StratifiedGroupKFold(_EVALUATION_FOLDS, shuffle=True, random_state=42)
    for train_index, test_index in folds.split(texts, labels, samples.domains):
        model = _new_model()
        train_labels = labels[train_index].tolist()
        model.fit(texts[train_index], train_labels, weights[train_index], _cv_folds(train_labels))
        verdicts[test_index] = [
            decide(row, config.BAYESIAN_THRESHOLDS) for row in model.predict_many(texts[test_index])
        ]

    def rate(actual: str, verdict: str) -> float:
        mask = labels == CATEGORIES.index(actual)
        return round(float(np.mean(verdicts[mask] == verdict)), 4) if mask.any() else 0.0

    flagged = verdicts == SPAM
    correct = labels[flagged] == CATEGORIES.index(SPAM)
    return {
        "ham_as_spam": rate(HAM, SPAM),
        "ham_as_newsletter": rate(HAM, NEWSLETTER),
        "newsletter_as_spam": rate(NEWSLETTER, SPAM),
        "spam_found": rate(SPAM, SPAM),
        "newsletter_found": rate(NEWSLETTER, NEWSLETTER),
        "spam_precision": round(float(np.mean(correct)), 4) if flagged.any() else 0.0,
    }


def train() -> dict[str, Any]:
    """Trainiert auf allen Beispielen, speichert Modell und Messwerte."""
    samples = load_training_set()
    counts = samples.counts()
    if not counts[HAM] or not counts[SPAM]:
        raise ValueError("Training benötigt mindestens je ein HAM- und ein SPAM-Beispiel")

    metrics = evaluate(samples)
    model = _new_model()
    model.fit(samples.texts, samples.labels, samples.weights, _cv_folds(samples.labels))
    model.save()

    report = {
        "last_trained": datetime.now().isoformat(timespec="seconds"),
        "counts": counts,
        "ignored_auto_samples": samples.ignored,
        "metrics": metrics,
    }
    with history_path().open("a", encoding="utf-8") as f:
        f.write(json.dumps(report, ensure_ascii=False) + "\n")
    logging.info(f"Training abgeschlossen: {report}")
    return report


def history_path() -> Path:
    """Verlauf aller Trainings, eine JSON-Zeile pro Lauf."""
    return config.BAYESIAN_MODEL_PATH.parent / "metrics_history.jsonl"


def read_history() -> list[dict[str, Any]]:
    """Alle bisherigen Trainings, ältestes zuerst."""
    if not history_path().exists():
        return []
    return [json.loads(line) for line in history_path().read_text(encoding="utf-8").splitlines()]
