"""Logging-Einrichtung für Filter und Management-Tools (SSOT)."""

import logging
from logging.handlers import RotatingFileHandler

from config import LOG_BACKUP_COUNT, LOG_MAX_BYTES, LOG_PATH


def setup_logging() -> None:
    """Leitet alle Log-Meldungen in die rotierende Log-Datei um.

    Nur aus einem Einstiegspunkt (main) aufrufen, nie beim Import.
    """
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        LOG_PATH, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[handler],
        force=True,
    )
