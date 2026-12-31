"""Lesen und Schreiben der eigenen White- und Blacklist (SSOT)."""

from collections.abc import Iterator
from pathlib import Path

from config import LIST_FILES
from constants import MAX_LIST_ENTRY_LENGTH
from utils import domain_of

LIST_TYPES = tuple(LIST_FILES)


def strip_comment(line: str) -> str:
    """Entfernt Kommentare (# und ;) sowie Leerraum."""
    return line.split("#")[0].split(";")[0].strip()


def normalize(entry: str) -> str:
    """Vereinheitlicht einen Eintrag: Kleinbuchstaben, '@firma.de' wird 'firma.de'."""
    return entry.strip().lower().removeprefix("@")


def validate(entry: str) -> str | None:
    """Fehlertext für einen normalisierten Eintrag, None wenn er gültig ist."""
    if not entry:
        return "Leerer Eintrag"
    if len(entry) > MAX_LIST_ENTRY_LENGTH:
        return f"Eintrag zu lang (max. {MAX_LIST_ENTRY_LENGTH} Zeichen)"
    if any(char.isspace() for char in entry):
        return "Eintrag darf keine Leerzeichen enthalten"
    if entry.count("@") > 1:
        return "Ungültige E-Mail-Adresse (mehrere @)"
    return None


def read_lines(path: Path) -> list[str]:
    """Einträge einer Listendatei ohne Kommentare, leer falls sie fehlt."""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [entry for line in lines if (entry := strip_comment(line))]


def read_entries(list_type: str) -> set[str]:
    """Alle Einträge einer Liste, normalisiert."""
    return {normalize(line) for line in read_lines(LIST_FILES[list_type])}


def add_entry(list_type: str, entry: str) -> bool:
    """Fügt einen Eintrag hinzu. False, wenn er schon vorhanden war."""
    entry = normalize(entry)
    if error := validate(entry):
        raise ValueError(error)
    if entry in read_entries(list_type):
        return False
    path = LIST_FILES[list_type]
    path.parent.mkdir(parents=True, exist_ok=True)
    content = path.read_text(encoding="utf-8") if path.exists() else ""
    # Fehlt der Zeilenumbruch am Dateiende, würden zwei Einträge verkleben
    separator = "" if not content or content.endswith("\n") else "\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{separator}{entry}\n")
    return True


def remove_entry(list_type: str, entry: str) -> bool:
    """Entfernt einen Eintrag, Kommentare bleiben erhalten. False, wenn er fehlte."""
    path = LIST_FILES[list_type]
    entry = normalize(entry)
    if entry not in read_entries(list_type):
        return False
    lines = path.read_text(encoding="utf-8").splitlines()
    kept = [line for line in lines if normalize(strip_comment(line)) != entry]
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    return True


def parent_domains(sender: str) -> Iterator[str]:
    """Domain des Absenders und alle übergeordneten, ohne die reine TLD."""
    parts = domain_of(sender).split(".")
    for start in range(len(parts) - 1):
        yield ".".join(parts[start:])


def matches_entry(sender: str, entry: str) -> bool:
    """True bei exakter Adresse, passender Domain oder Subdomain."""
    entry = normalize(entry)
    return sender == entry if "@" in entry else entry in parent_domains(sender)
