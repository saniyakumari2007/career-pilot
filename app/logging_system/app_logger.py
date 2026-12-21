"""Rotating structured file logger with automatic secret redaction."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from app.config.settings import get_settings
from app.utils.security import redact_secrets


class SecretRedactionFilter(logging.Filter):
    """Scrub API keys, bearer tokens, and configured secrets before writing logs."""

    def __init__(self, extra_secrets: tuple[str, ...] = ()) -> None:
        super().__init__()
        self._extra_secrets = extra_secrets

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_secrets(rendered, extra_secrets=self._extra_secrets)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
        except Exception:
            # Never break application logging during sanitization.
            pass
        return True


def get_app_logger(name: str = "career_pilot") -> logging.Logger:
    """Return a configured logger writing to console and rotating log file."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    settings = get_settings()
    settings.ensure_directories()
    level = getattr(logging, settings.log_level, logging.INFO)
    logger.setLevel(level)
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    redactor = SecretRedactionFilter(extra_secrets=settings.configured_secrets())

    file_handler = RotatingFileHandler(
        filename=settings.logs_dir / "career_pilot.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redactor)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(redactor)
    logger.addHandler(stream_handler)

    return logger
