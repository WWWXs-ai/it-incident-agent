"""Contracts shared by fixture and enterprise operations adapters."""

from __future__ import annotations

from typing import Protocol

from app.models import KnowledgeDocument, LogEvent, ServiceHealth


class IntegrationError(RuntimeError):
    """Raised when an external operations system cannot satisfy a request."""


class OperationsAdapter(Protocol):
    """Read-only boundary used by the tools exposed to the agent."""

    def get_service_health(self, service: str) -> ServiceHealth:
        ...

    def query_error_logs(self, service: str, limit: int) -> list[LogEvent]:
        ...

    def search_knowledge(self, query: str, limit: int) -> list[KnowledgeDocument]:
        ...
