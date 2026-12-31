"""
Lernen aus Korrekturen und gesicherten Fällen.

Der Filter merkt sich im Ledger (ledger.py), wohin er jede Mail gelegt hat. Liegt sie beim
nächsten Lauf woanders, hat der Nutzer sie verschoben. Diese Korrektur wird zum
Trainingsbeispiel. Eigene Modell-Urteile werden nie zu Beispielen, sonst würde
der Filter seine Fehler verstärken.

Dateinamen in data/training/<kategorie>/:
  korrektur_*.eml  vom Nutzer korrigiert, dreifach gewichtet, nie gelöscht
  sicher_*.eml     durch Listen, DNSBL oder Auth-Prüfung belegt, rotierend
  auto_*.eml       Altbestand bis v0.6.0, wird beim Training ignoriert
"""

import logging
from collections.abc import Iterator
from pathlib import Path

from constants import CATEGORIES, MAX_AUTO_SAMPLES
from utils import parse_mail

CORRECTION_PREFIX = "korrektur_"
TRUSTED_PREFIX = "sicher_"
LEGACY_PREFIX = "auto_"

class SampleStore:
    """Schreibt Trainingsbeispiele und entscheidet, wann neu trainiert wird."""

    def __init__(self, training_dir: Path, max_trusted: int = MAX_AUTO_SAMPLES) -> None:
        self.training_dir = training_dir
        self.max_trusted = max_trusted

    def _folder(self, category: str) -> Path:
        return self.training_dir / category.lower()

    def _existing(self, content_hash: str) -> Iterator[Path]:
        """Gelernte Beispiele mit diesem Inhalt, egal in welcher Kategorie."""
        for category in CATEGORIES:
            for prefix in (CORRECTION_PREFIX, TRUSTED_PREFIX):
                path = self._folder(category) / f"{prefix}{content_hash}.eml"
                if path.exists():
                    yield path

    def add_correction(self, category: str, raw: bytes) -> None:
        """Übernimmt eine Nutzer-Korrektur und entfernt widersprechende Beispiele."""
        content_hash = parse_mail(raw).content_hash
        for path in self._existing(content_hash):
            path.unlink()
        self._write(category, CORRECTION_PREFIX, content_hash, raw)

    def add_trusted(self, category: str, raw: bytes) -> bool:
        """Übernimmt einen gesicherten Fall. False, wenn der Inhalt schon bekannt ist."""
        content_hash = parse_mail(raw).content_hash
        if any(self._existing(content_hash)):
            return False
        self._write(category, TRUSTED_PREFIX, content_hash, raw)
        self._prune(category)
        return True

    def _write(self, category: str, prefix: str, content_hash: str, raw: bytes) -> None:
        folder = self._folder(category)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{prefix}{content_hash}.eml").write_bytes(raw)
        logging.info(f"Trainingsbeispiel gespeichert: {category} {prefix}{content_hash}")

    def _prune(self, category: str) -> None:
        samples = sorted(
            self._folder(category).glob(f"{TRUSTED_PREFIX}*.eml"), key=lambda p: p.stat().st_mtime
        )
        for path in samples[: max(0, len(samples) - self.max_trusted)]:
            path.unlink()

    def new_since(self, *training_files: Path) -> tuple[int, int]:
        """(Korrekturen, gesicherte Fälle), die nach dem letzten Training dazukamen.

        training_files werden bei jedem Training geschrieben. Der Verlauf gehört dazu,
        sonst würde ein verworfenes Modell bei jedem Lauf neu berechnet.
        """
        trained_at = max((path.stat().st_mtime for path in training_files if path.exists()), default=0.0)

        def count(prefix: str) -> int:
            return sum(
                path.stat().st_mtime > trained_at
                for category in CATEGORIES
                for path in self._folder(category).glob(f"{prefix}*.eml")
            )

        return count(CORRECTION_PREFIX), count(TRUSTED_PREFIX)
