#!/usr/bin/env python3
"""Entfernt inhaltsgleiche Dateien aus data/training/ (läuft vor make train)."""

import hashlib
from pathlib import Path

from config import TRAINING_DIR
from constants import CATEGORIES


def remove_duplicates(folder: Path) -> tuple[int, int]:
    """Behält je Inhalt die Datei mit dem kürzesten Namen. (vorher, entfernt)"""
    seen: set[str] = set()
    removed = 0
    files = sorted(folder.glob("*.eml"), key=lambda path: (len(path.name), path.name))
    for path in files:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in seen:
            path.unlink()
            removed += 1
        seen.add(digest)
    return len(files), removed


def main() -> None:
    print("🧹 Bereinige Trainingsdaten...")
    for category in CATEGORIES:
        total, removed = remove_duplicates(TRAINING_DIR / category.lower())
        print(f"   {category:<12} {total - removed:4} Beispiele, {removed} Duplikate entfernt")


if __name__ == "__main__":
    main()
