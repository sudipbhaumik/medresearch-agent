"""
observability/logger.py
-----------------------
Structured JSON logger for medresearch-agent.
Every log line includes correlation_id and service metadata.
Usage:
    from observability.logger import get_logger
    logger = get_logger(__name__)
    logger.info("message", extra={"correlation_id": "abc123", "key": "value"})
"""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

# Context variable carrying the current request correlation ID.
_correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")


def set_correlation_id(cid: str) -> None:
    """Set the correlation ID for the current async context."""
    _correlation_id.set(cid)


def get_correlation_id() -> str:
    """Return the correlation ID for the current async context."""
    return _correlation_id.get()


class _JsonFormatter(logging.Formatter):
    """Emit every log record as a single-line JSON object."""

    SERVICE: str = "medresearch-agent"

    def format(self, record: logging.LogRecord) -> str:  # type: ignore[override]
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "service": self.SERVICE,
            "correlation_id": getattr(record, "correlation_id", get_correlation_id()) or "",
        }

        # Merge any extra fields the caller passed via extra={...}
        for key, value in record.__dict__.items():
            if key not in {
                "args", "created", "exc_info", "exc_text", "filename",
                "funcName", "levelname", "levelno", "lineno", "message",
                "module", "msecs", "msg", "name", "pathname", "process",
                "processName", "relativeCreated", "stack_info", "taskName",
                "thread", "threadName",
            }:
                if not key.startswith("_"):
                    payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


def get_logger(name: str) -> logging.Logger:
    """
    Return a named logger that emits structured JSON to stdout.

    Idempotent — calling multiple times with the same name returns the
    same logger without adding duplicate handlers.
    """
    logger = logging.getLogger(name)

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(_JsonFormatter())
        logger.addHandler(handler)
        logger.propagate = False

    # Honour LOG_LEVEL from settings if available; fall back to INFO.
    try:
        from config.settings import get_settings
        level_name = get_settings().log_level.upper()
    except Exception:
        level_name = "INFO"

    logger.setLevel(getattr(logging, level_name, logging.INFO))
    return logger
