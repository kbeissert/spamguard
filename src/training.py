"""
Training und Qualitätsmessung des Modells.

Jedes Training misst die Qualität mit Mails von Absender-Domains, die das Modell
in der jeweiligen Runde nicht kennt. Die Werte landen in metrics_history.jsonl.
Daran lässt sich ablesen, ob der Filter tatsächlich besser wird. Misst ein neues
Modell deutlich schlechter als das aktive, wird es verworfen.
"""

import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
from sklearn.model_selection import StratifiedGroupKFold

import config
from bayesian_filter import BayesianFilter, decide, extract_features
from constants import (
    CATEGORIES,
    CORRECTION_WEIGHT,
    HAM,
    MAX_QUALITY_LOSS,
    NEWSLETTER,
    SPAM,
)
from learning import CORRECTION_PREFIX, LEGACY_PREFIX
from utils import domain_of, parse_mail

_EVALUATION_FOLDS = 5

# hard_ham trennt nur HAM von unsicher und ändert keinen der Messwerte
_METRIC_THRESHOLDS = ("hard_spam", "newsletter")

METRIC_LABELS = {
    "ham_as_spam": "gute Mails fälschlich als Spam",
    "ham_as_newsletter": "gute Mails fälschlich als Newsletter",
    "newsletter_as_spam": "Newsletter fälschlich als Spam",
    "spam_found": "Spam erkannt",
    "newsletter_found": "Newsletter erkannt",
    "spam_precision": "Anteil echter Spam unter allen Spam-Urteilen",
}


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
            samples.domains.append(domain_of(mail.sender) or path.name)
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


def _active_metrics() -> dict[str, float] | None:
    """Messwerte des aktiven Modells. None, wenn sie nicht vergleichbar sind."""
    active = [report for report in read_history() if report.get("active", True)]
    if not active or not config.BAYESIAN_MODEL_PATH.exists():
        return None
    # Andere Schwellen verschieben die Werte, ohne dass sich das Modell ändert. Bis v0.7.0
    # wurden sie nicht vermerkt, dann gelten die heutigen.
    measured_with = active[-1].get("thresholds", config.BAYESIAN_THRESHOLDS)
    if any(measured_with[name] != config.BAYESIAN_THRESHOLDS[name] for name in _METRIC_THRESHOLDS):
        return None
    metrics: dict[str, float] | None = active[-1]["metrics"]
    return metrics


def find_losses(old: dict[str, float] | None, new: dict[str, float] | None) -> list[str]:
    """Messwerte, die sich zu stark verschlechtert haben, als lesbarer Text."""
    if not old:
        return []
    if not new:  # ungemessen übernehmen hieße, den Schutz gerade dann abzuschalten
        return ["Qualität nicht mehr messbar, zu wenige verschiedene Absender je Kategorie"]
    losses = []
    for name, allowed in MAX_QUALITY_LOSS.items():
        change = new[name] - old[name]
        worse_by = -change if name.endswith("_found") else change
        if worse_by > allowed:
            losses.append(f"{METRIC_LABELS[name]}: {new[name]:.1%} statt {old[name]:.1%}")
    return losses


def train(force: bool = False) -> dict[str, Any]:
    """Trainiert auf allen Beispielen und speichert Modell und Messwerte.

    Ist das neue Modell deutlich schlechter, bleibt das alte aktiv. Der Bericht nennt
    dann die Gründe unter "losses". force übernimmt es trotzdem.
    """
    samples = load_training_set()
    counts = samples.counts()
    if not counts[HAM] or not counts[SPAM]:
        raise ValueError("Training benötigt mindestens je ein HAM- und ein SPAM-Beispiel")

    metrics = evaluate(samples)
    losses = [] if force else find_losses(_active_metrics(), metrics)
    if not losses:
        model = _new_model()
        model.fit(samples.texts, samples.labels, samples.weights, _cv_folds(samples.labels))
        model.save()

    report = {
        "last_trained": datetime.now().isoformat(timespec="seconds"),
        "counts": counts,
        "ignored_auto_samples": samples.ignored,
        "metrics": metrics,
        "thresholds": config.BAYESIAN_THRESHOLDS,
        "active": not losses,
        "losses": losses,
    }
    path = config.training_history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(report, ensure_ascii=False) + "\n")
    logging.info(f"Training abgeschlossen: {report}")
    return report


def read_history() -> list[dict[str, Any]]:
    """Alle bisherigen Trainings, ältestes zuerst."""
    path = config.training_history_path()
    if not path.exists():
        return []
    reports = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            reports.append(json.loads(line))
        except json.JSONDecodeError:  # etwa nach einem Absturz beim Schreiben
            logging.warning(f"{path.name}, Zeile {number} unlesbar, wird übergangen")
    return reports
