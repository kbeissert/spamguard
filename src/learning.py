"""
Lernen aus Korrekturen und gesicherten Fällen.

Der Filter merkt sich im Ledger, wohin er jede Mail gelegt hat. Liegt sie beim
nächsten Lauf woanders, hat der Nutzer sie verschoben. Diese Korrektur wird zum
Trainingsbeispiel. Eigene Modell-Urteile werden nie zu Beispielen, sonst würde
der Filter seine Fehler verstärken.

Dateinamen in data/training/<kategorie>/:
  korrektur_*.eml  vom Nutzer korrigiert, dreifach gewichtet, nie gelöscht
  sicher_*.eml     durch Listen, DNSBL oder Auth-Prüfung belegt, rotierend
  auto_*.eml       Altbestand bis v0.6.0, wird beim Training ignoriert
"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from constants import CATEGORIES, MAX_AUTO_SAMPLES
from utils import parse_mail

CORRECTION_PREFIX = "korrektur_"
TRUSTED_PREFIX = "sicher_"
LEGACY_PREFIX = "auto_"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS signers (
    entry TEXT PRIMARY KEY,
    always_signs INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS successes (
    account TEXT PRIMARY KEY,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS placements (
    account TEXT NOT NULL,
    mail_key TEXT NOT NULL,
    category TEXT NOT NULL,
    corrected INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (account, mail_key)
);
"""


@dataclass(frozen=True)
class Placement:
    """Ablageort einer Mail. corrected: vom Nutzer bestimmt und damit endgültig.

    UNSURE liegt im Posteingang und wartet auf die LLM-Stufe.
    """

    category: str
    corrected: bool = False


class Ledger:
    """Merkt sich je Konto, in welche Kategorie jede Mail einsortiert wurde."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._db = connection
        self._db.executescript(_SCHEMA)

    @classmethod
    @contextmanager
    def open(cls, path: Path) -> Iterator["Ledger"]:
        """Öffnet den Ledger. Jeder Eintrag wird sofort gespeichert."""
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, isolation_level=None)
        try:
            yield cls(connection)
        finally:
            connection.close()

    def placements(self, account: str) -> dict[str, Placement]:
        """Alle bekannten Mails eines Kontos, nach Mail-Schlüssel."""
        rows = self._db.execute(
            "SELECT mail_key, category, corrected FROM placements WHERE account = ?", (account,)
        )
        return {key: Placement(category, bool(corrected)) for key, category, corrected in rows}

    def record(self, account: str, mail_key: str, placement: Placement) -> None:
        """Speichert den aktuellen Ablageort einer Mail."""
        self._db.execute(
            "INSERT OR REPLACE INTO placements VALUES (?, ?, ?, ?, ?)",
            (
                account,
                mail_key,
                placement.category,
                int(placement.corrected),
                datetime.now().isoformat("T", "seconds"),
            ),
        )

    def always_signs(self, entry: str) -> bool | None:
        """Signiert dieser Whitelist-Eintrag immer? None, solange er unbekannt ist."""
        row = self._db.execute("SELECT always_signs FROM signers WHERE entry = ?", (entry,)).fetchone()
        return bool(row[0]) if row else None

    def record_signer(self, entry: str, always_signs: bool) -> None:
        """Merkt sich, ob ein Whitelist-Eintrag gültig signiert."""
        self._db.execute("INSERT OR REPLACE INTO signers VALUES (?, ?)", (entry, int(always_signs)))

    def record_success(self, account: str) -> None:
        """Merkt sich, wann ein Konto zuletzt vollständig durchlief."""
        now = datetime.now().isoformat("T", "seconds")
        self._db.execute("INSERT OR REPLACE INTO successes VALUES (?, ?)", (account, now))

    def last_success(self, account: str) -> datetime | None:
        """Zeitpunkt des letzten vollständigen Laufs, None wenn es keinen gab."""
        row = self._db.execute("SELECT at FROM successes WHERE account = ?", (account,)).fetchone()
        return datetime.fromisoformat(row[0]) if row else None


class SampleStore:
    """Schreibt Trainingsbeispiele und entscheidet, wann neu trainiert wird."""

    def __init__(self, training_dir: Path, max_trusted: int = MAX_AUTO_SAMPLES) -> None:
        self.training_dir = training_dir
        self.max_trusted = max_trusted

    def _folder(self, category: str) -> Path:
        return self.training_dir / category.lower()

    def add_correction(self, category: str, raw: bytes) -> None:
        """Übernimmt eine Nutzer-Korrektur und entfernt widersprechende Beispiele."""
        content_hash = parse_mail(raw).content_hash
        for other in CATEGORIES:
            for prefix in (CORRECTION_PREFIX, TRUSTED_PREFIX):
                (self._folder(other) / f"{prefix}{content_hash}.eml").unlink(missing_ok=True)
        self._write(category, CORRECTION_PREFIX, content_hash, raw)

    def add_trusted(self, category: str, raw: bytes) -> bool:
        """Übernimmt einen gesicherten Fall. False, wenn der Inhalt schon bekannt ist."""
        content_hash = parse_mail(raw).content_hash
        for other in CATEGORIES:
            for prefix in (CORRECTION_PREFIX, TRUSTED_PREFIX):
                if (self._folder(other) / f"{prefix}{content_hash}.eml").exists():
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
