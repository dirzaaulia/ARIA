"""Structured JSON logging with correlation contextvars (request_id, mission_id)."""

import contextvars
import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from aria.domain.dlp import redact_secrets

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="")
mission_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("mission_id", default="")


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON for industry-grade log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact_secrets(record.getMessage()),
        }
        if req_id := request_id_var.get():
            payload["request_id"] = req_id
        if msn_id := mission_id_var.get():
            payload["mission_id"] = msn_id
        if record.exc_info:
            payload["exc"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_structured_logging(level: int = logging.INFO) -> None:
    """Attach JSON formatter to the root aria logger once."""
    root = logging.getLogger("aria")
    if any(isinstance(h.formatter, JsonLogFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    root.setLevel(level)
    root.addHandler(handler)
    root.propagate = False
