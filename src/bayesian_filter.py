"""
Statistischer Klassifikator: der Kern der Spam-Erkennung.

TF-IDF-Merkmale, ausgewertet von Naive Bayes und einer logistischen Regression,
deren Wahrscheinlichkeiten gemittelt werden. Bayes allein übersieht bei
unbekannten Absendern deutlich mehr Spam (Messwerte: docs/CODE_REVIEW.md).

Das Modell kennt HAM und SPAM, mit Newsletter-Beispielen auch NEWSLETTER.
"""

import logging
import os
import pickle
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import VotingClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB

from constants import CATEGORIES, HAM, MAX_FEATURES, NEWSLETTER, SPAM, UNSURE
from utils import ParsedMail, domain_of

# Adressen und Domains bleiben als ein Token erhalten
_TOKEN_PATTERN = r"(?u)\b[\w\.-]+@[\w\.-]+\b|\b[\w\.-]+\.[\w]+\b|\b\w\w+\b"

_SPAM_KEYWORDS = (
    "gewinn", "gratis", "kostenlos", "viagra", "bitcoin", "krypto",
    "kredit", "sofort", "jetzt", "klick", "hier", "angebot",
    "free", "winner", "congratulations", "urgent", "act now", "limited",
    "casino", "lottery", "million", "inheritance", "prince",
)
_MAX_SIGNAL_REPEAT = 5
_CAPS_RATIO_THRESHOLD = 0.3


def extract_features(mail: ParsedMail) -> str:
    """Text für den Vektorisierer: gewichteter Absender, Spam-Signale, Betreff, Inhalt."""
    domain = domain_of(mail.sender)
    text = f"{mail.subject} {mail.body}"
    letters = [char for char in text if char.isalpha()]
    caps_ratio = sum(char.isupper() for char in letters) / len(letters) if letters else 0.0
    keyword_hits = sum(keyword in text.lower() for keyword in _SPAM_KEYWORDS)

    signals = {
        "HIGH_CAPS": int(caps_ratio * 10) if caps_ratio > _CAPS_RATIO_THRESHOLD else 0,
        "SPECIAL_CHARS": len(re.findall(r"[!$€£¥₹]{3,}", text)),
        "EXCESSIVE_PUNCT": len(re.findall(r"[!?\.]{3,}", text)),
        "MANY_URLS": min(len(re.findall(r"https?://\S+", text)), _MAX_SIGNAL_REPEAT),
        "SPAM_KEYWORD": min(keyword_hits, _MAX_SIGNAL_REPEAT),
        "LIST_UNSUBSCRIBE_HEADER": 3 if mail.bulk else 0,
    }
    tokens = [mail.sender] * 3 + [domain] * 3
    for name, count in signals.items():
        tokens += [name] * count
    return " ".join([*tokens, text])


def decide(probabilities: dict[str, float], thresholds: dict[str, float]) -> str:
    """Übersetzt Wahrscheinlichkeiten in HAM, SPAM, NEWSLETTER oder UNSURE."""
    spam = probabilities[SPAM]
    ham = probabilities[HAM]
    newsletter = probabilities.get(NEWSLETTER, 0.0)
    if spam > thresholds["hard_spam"]:
        return SPAM
    if newsletter > thresholds["newsletter"] and newsletter > ham:
        return NEWSLETTER
    if spam < thresholds["hard_ham"] and ham >= newsletter:
        return HAM
    return UNSURE


class BayesianFilter:
    """Lädt, trainiert und befragt das Modell."""

    def __init__(
        self, model_path: Path, vectorizer_path: Path, max_features: int = MAX_FEATURES
    ) -> None:
        self.model_path = model_path
        self.vectorizer_path = vectorizer_path
        self.vectorizer: Any = TfidfVectorizer(
            max_features=max_features, token_pattern=_TOKEN_PATTERN
        )
        self.classifier: Any = None

    @property
    def ready(self) -> bool:
        """True, sobald ein Modell geladen oder trainiert ist."""
        return self.classifier is not None

    def load(self) -> bool:
        """Lädt das gespeicherte Modell. False, wenn es fehlt oder unlesbar ist."""
        try:
            vectorizer = pickle.loads(self.vectorizer_path.read_bytes())
            classifier = pickle.loads(self.model_path.read_bytes())
        except FileNotFoundError:
            logging.warning(f"Kein Modell gefunden ({self.model_path}). Erstellen: make train")
            return False
        except Exception as e:  # pickle kann bei Versionswechseln beliebige Fehler werfen
            logging.error(f"Modell unlesbar, bitte 'make train' ausführen: {e}", exc_info=True)
            return False
        self.vectorizer, self.classifier = vectorizer, classifier
        return True

    def fit(
        self,
        texts: Sequence[str],
        labels: Sequence[int],
        weights: Sequence[float] | None = None,
        cv_folds: int = 5,
    ) -> None:
        """Trainiert neu auf allen Beispielen. Labels sind Indizes in CATEGORIES."""
        self.classifier = VotingClassifier(
            [
                ("bayes", CalibratedClassifierCV(MultinomialNB(), cv=cv_folds, method="isotonic")),
                ("logreg", LogisticRegression(C=10, max_iter=2000)),
            ],
            voting="soft",
        )
        features = self.vectorizer.fit_transform(texts)
        self.classifier.fit(features, labels, sample_weight=weights)

    def predict_many(self, texts: Sequence[str]) -> list[dict[str, float]]:
        """Wahrscheinlichkeiten je Kategorie für mehrere Merkmalstexte."""
        rows = self.classifier.predict_proba(self.vectorizer.transform(texts))
        names = [CATEGORIES[int(index)] for index in self.classifier.classes_]
        return [dict(zip(names, map(float, row), strict=True)) for row in rows]

    def predict(self, mail: ParsedMail) -> dict[str, float]:
        """Wahrscheinlichkeiten je Kategorie für eine Mail."""
        return self.predict_many([extract_features(mail)])[0]

    def save(self) -> None:
        """Speichert das Modell. Der Vorgänger bleibt als .bak erhalten."""
        pairs = ((self.vectorizer_path, self.vectorizer), (self.model_path, self.classifier))
        for path, content in pairs:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.with_suffix(".tmp").write_bytes(pickle.dumps(content))
        for path, _ in pairs:
            if path.exists():
                os.replace(path, path.with_suffix(".bak"))
            os.replace(path.with_suffix(".tmp"), path)
