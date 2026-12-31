"""Mitteilungen in macOS. Auf anderen Systemen steht der Hinweis nur im Log."""

import logging
import subprocess

_SCRIPT = """on run argv
display notification (item 2 of argv) with title (item 1 of argv) sound name "Basso"
end run"""


def notify(title: str, text: str) -> None:
    """Zeigt eine Mitteilung. Scheitert sie, läuft der Aufrufer weiter."""
    try:
        result = subprocess.run(
            ["osascript", "-e", _SCRIPT, title, text], capture_output=True, text=True, check=False
        )
    except OSError as e:
        logging.warning(f"Mitteilung nicht möglich: {e}")
        return
    if result.returncode:
        logging.error(f"Mitteilung nicht möglich: {result.stderr.strip()}")
