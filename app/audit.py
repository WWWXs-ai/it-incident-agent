"""Audit events emitted by the agent runtime."""

from __future__ import annotations

import re
from datetime import datetime
from threading import Lock
from typing import Any, Protocol

from pydantic import BaseModel, Field

from app.models import utc_now

SECRET_PATTERN = re.compile(r"(?i)(api[_-]?key|authorization|token|password)\s*[:=]\s*[^\s,]+")


def redact(value: Any) -> Any:
    if isinstance(value, str):
        return SECRET_PATTERN.sub(r"\1=[REDACTED]", value)
    if isinstance(value, dict):
        return {
            key: (
                "[REDACTED]"
                if key.lower() in {"api_key", "authorization", "token", "password"}
                else redact(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


class AuditEvent(BaseModel):
    sequence: int = Field(ge=1)
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class AuditSink(Protocol):
    def emit(self, event_type: str, payload: dict[str, Any]) -> AuditEvent:
        ...


class InMemoryAuditSink:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []
        self._lock = Lock()

    def emit(self, event_type: str, payload: dict[str, Any]) -> AuditEvent:
        with self._lock:
            event = AuditEvent(
                sequence=len(self.events) + 1,
                event_type=event_type,
                payload=redact(payload),
            )
            self.events.append(event)
            return event
