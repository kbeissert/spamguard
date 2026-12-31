"""Sperre für Filter und Training: Es läuft immer nur einer von beiden."""

import fcntl
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def single_run(path: Path) -> Iterator[bool]:
    """Liefert False, wenn die Sperre schon vergeben ist."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True
