"""Structured JSON logging with secret masking. Nothing sensitive may reach a log line."""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from typing import Any

_MASK_KEYS = re.compile(
    r"(token|secret|key|password|authorization|bearer|pat)\b", re.IGNORECASE
)
_SECRET_VALUES: set[str] = set()


def register_secret(value: str) -> None:
    """Register a real secret so it is replaced by *** in every log record."""
    if value and len(value) >= 6:
        _SECRET_VALUES.add(value)


def scrub(text: str) -> str:
    """Redact registered secrets and key-shaped strings from any text
    (log lines AND anything about to be written to persistent memory)."""
    for secret in _SECRET_VALUES:
        if secret in text:
            text = text.replace(secret, "***")
    text = re.sub(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b", "***", text)
    text = re.sub(r"\b(sk|ghp|glpat|gsk)-[A-Za-z0-9_-]{16,}\b", "***", text)
    return text


class _SafeFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        msg = super().format(record)
        for secret in _SECRET_VALUES:
            if secret in msg:
                msg = msg.replace(secret, "***")
        # Telegram tokens, bearer tokens, long opaque ids
        msg = re.sub(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b", "***", msg)
        msg = re.sub(r"\b(sk|ghp|glpat)-[A-Za-z0-9_-]{16,}\b", "***", msg)
        return msg


def setup(level: str | None = None) -> logging.Logger:
    lvl = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    root = logging.getLogger("saqr")
    if root.handlers:
        return root
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_SafeFormatter("%(message)s"))
    root.addHandler(handler)
    root.setLevel(lvl)
    root.propagate = False
    return root


log = setup()


def event(name: str, **fields: Any) -> None:
    """One JSON object per line - greppable and machine-readable in Actions."""
    payload: dict[str, Any] = {"event": name}
    for key, value in fields.items():
        if _MASK_KEYS.search(key):
            payload[key] = "***"
        elif isinstance(value, (dict, list, tuple)):
            payload[key] = value
        else:
            payload[key] = str(value) if not isinstance(value, (int, float, bool, type(None))) else value
    log.info(json.dumps(payload, ensure_ascii=False, default=str))
