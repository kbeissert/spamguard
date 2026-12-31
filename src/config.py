"""
Konfigurations-Loader: liest YAML und .env und stellt die Werte bereit.

Zugangsdaten werden erst bei get_accounts() gelesen. Training, Benchmark und
Tests funktionieren dadurch ohne accounts.yaml.
"""

import os
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

import constants as c

load_dotenv()

PROJECT_ROOT = Path(__file__).parent.parent

_ACCOUNT_FIELDS = ("name", "user", "password", "server", "port", "spam_folder")


def _resolve(path: str | Path) -> Path:
    """Löst einen Pfad relativ zum Projekt-Root auf."""
    resolved = Path(path).expanduser()
    return resolved if resolved.is_absolute() else PROJECT_ROOT / resolved


def _load_settings() -> dict[str, Any]:
    settings_file = PROJECT_ROOT / "config" / "settings.yaml"
    try:
        with settings_file.open("r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError as e:
        raise FileNotFoundError(
            f"config/settings.yaml nicht gefunden: {settings_file}\n"
            "Erstelle die Datei: cp config/settings.yaml.example config/settings.yaml"
        ) from e
    except yaml.YAMLError as e:
        raise ValueError(f"Fehler beim Parsen von settings.yaml: {e}") from e


# ============================================
# Accounts
# ============================================


def _read_accounts_file(yaml_path: str | Path) -> Any:
    path = _resolve(yaml_path)
    try:
        with path.open("r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except FileNotFoundError as e:
        raise FileNotFoundError(f"❌ accounts.yaml nicht gefunden: {path}") from e
    except yaml.YAMLError as e:
        raise ValueError(f"❌ Fehler beim Parsen von accounts.yaml: {e}") from e


def load_accounts_from_yaml(yaml_path: str | Path) -> list[dict[str, Any]]:
    """Lädt und validiert alle Accounts mit enabled: true."""
    data = _read_accounts_file(yaml_path)
    if not data or "accounts" not in data:
        raise ValueError("accounts.yaml muss einen 'accounts' Schlüssel enthalten")

    accounts = [acc for acc in data["accounts"] if acc.get("enabled", False)]
    if not accounts:
        raise ValueError("Keine aktiven Accounts in accounts.yaml gefunden (enabled: true)")

    for acc in accounts:
        missing = [field for field in _ACCOUNT_FIELDS if field not in acc]
        if missing:
            raise ValueError(f"Account '{acc.get('name', 'unknown')}' fehlen Felder: {missing}")
    return accounts


@lru_cache(maxsize=1)
def get_accounts() -> list[dict[str, Any]]:
    """Aktive Accounts, beim ersten Zugriff geladen."""
    return load_accounts_from_yaml(_accounts_file())


def _accounts_file() -> str:
    return os.getenv("ACCOUNTS_FILE", "config/accounts.yaml")


@lru_cache(maxsize=1)
def get_llm_api_key() -> str:
    """Schlüssel für den LLM-Server aus accounts.yaml, leer wenn keiner nötig ist."""
    try:
        data = _read_accounts_file(_accounts_file())
    except FileNotFoundError:
        return ""
    return str((data or {}).get("llm_api_key") or "")


# ============================================
# settings.yaml
# ============================================

_settings = _load_settings()


def _section(*keys: str) -> dict[str, Any]:
    """Liefert einen (verschachtelten) Abschnitt, leer falls nicht vorhanden."""
    node: Any = _settings
    for key in keys:
        node = (node or {}).get(key)
    return node or {}


# --- Filter ---
_filter = _section("filter")
FILTER_MODE: str = _filter.get("mode", "count")
LIMIT = int(_filter.get("limit", 50))
DAYS_BACK = int(_filter.get("days_back", 7))
MARK_HAM_AS_READ: bool = _filter.get("mark_ham_as_read", False)
ALERT_AFTER = timedelta(hours=float(_filter.get("alert_after_hours", c.ALERT_AFTER_HOURS)))
AUTOSTART_INTERVAL_MINUTES = int(_filter.get("interval_minutes", c.AUTOSTART_INTERVAL_MINUTES))

# --- Logging (Priorität: Umgebungsvariable LOG_PATH > settings.yaml > Default) ---
_logging = _section("logging")
LOG_PATH = _resolve(os.getenv("LOG_PATH") or _logging.get("log_path", "logs/spam_filter.log"))
LOG_MAX_BYTES = int(_logging.get("max_bytes", 10 * 1024 * 1024))
LOG_BACKUP_COUNT = int(_logging.get("backup_count", 3))

# --- LLM ---
LLM_CONFIG = _section("llm")
_diagnostics = _section("llm_diagnostics")
LLM_FORCE: bool = _diagnostics.get("force", False)
LLM_USE_BAYESIAN_SCORE: bool = _diagnostics.get("use_bayesian_score", True)

# --- Bayesian ---
_bayesian = _section("bayesian")
BAYESIAN_ENABLED: bool = _bayesian.get("enabled", False)
BAYESIAN_THRESHOLDS: dict[str, float] = {
    "hard_ham": 0.3,
    "hard_spam": 0.6,
    "newsletter": 0.35,
    **_section("bayesian", "thresholds"),
}
BAYESIAN_MODEL_PATH = _resolve(_bayesian.get("model_path", "data/models/bayesian_model.pkl"))
BAYESIAN_VECTORIZER_PATH = _resolve(_bayesian.get("vectorizer_path", "data/models/vectorizer.pkl"))


def training_history_path() -> Path:
    """Verlauf aller Trainings, eine JSON-Zeile pro Lauf."""
    return BAYESIAN_MODEL_PATH.parent / "metrics_history.jsonl"


_training = _section("bayesian", "training")
MAX_FEATURES = int(_training.get("feature_count", c.MAX_FEATURES))
CV_FOLDS_MIN = int(_training.get("cv_folds_min", c.CV_FOLDS_MIN))
CV_FOLDS_MAX = int(_training.get("cv_folds_max", c.CV_FOLDS_MAX))
MIN_SAMPLES_WARNING = int(_training.get("min_samples_warning", c.MIN_SAMPLES_WARNING))

_newsletter = _section("bayesian", "newsletter")
NEWSLETTER_ROUTING: str = _newsletter.get("routing", "ham")
NEWSLETTER_FOLDER: str = _newsletter.get("folder", "Newsletter")

# --- Lernen (0 oder false schaltet den jeweiligen Auslöser ab) ---
_auto_training = _section("auto_training")
AUTO_TRAINING_ENABLED: bool = _auto_training.get("enabled", True)
LEARN_FROM_CORRECTIONS: bool = _auto_training.get("from_corrections", True)
# max_spam_samples hieß der Schlüssel bis v0.6.0, als nur Spam gesammelt wurde
AUTO_TRAINING_MAX_SAMPLES = int(
    _auto_training.get("max_samples", _auto_training.get("max_spam_samples", c.MAX_AUTO_SAMPLES))
)
AUTO_TRAINING_RETRAIN_EVERY = int(_auto_training.get("retrain_every", c.RETRAIN_EVERY))
AUTO_TRAINING_RETRAIN_AFTER_CORRECTIONS = int(
    _auto_training.get("retrain_after_corrections", c.RETRAIN_AFTER_CORRECTIONS)
)

# ============================================
# Listen (.env)
# ============================================

USE_LISTS = os.getenv("USE_LISTS", "true").lower() == "true"
FORCE_LIST_UPDATE = os.getenv("FORCE_LIST_UPDATE", "false").lower() == "true"
LIST_UPDATE_INTERVAL = int(
    os.getenv("LIST_UPDATE_INTERVAL", str(c.EXTERNAL_LIST_UPDATE_INTERVAL_HOURS))
)
LIST_FILES: dict[str, Path] = {
    "whitelist": _resolve(os.getenv("WHITELIST_FILE", "data/lists/whitelist.txt")),
    "blacklist": _resolve(os.getenv("BLACKLIST_FILE", "data/lists/blacklist.txt")),
}
EXTERNAL_LISTS_DIR = _resolve(os.getenv("LISTS_CACHE_DIR", "data/lists")) / "external"
BLACKLIST_SOURCES_FILE = PROJECT_ROOT / "config" / "blacklists.yaml"

# ============================================
# Weitere Pfade
# ============================================

TRAINING_DIR = PROJECT_ROOT / "data" / "training"
LEDGER_PATH = PROJECT_ROOT / "data" / "state" / "ledger.sqlite3"
HEALTH_STATE_PATH = PROJECT_ROOT / "data" / "state" / "health.json"
LOCK_PATH = PROJECT_ROOT / "data" / "state" / "filter.lock"
SYSTEM_PROMPT_FILE = PROJECT_ROOT / "config" / "system_prompt.txt"
