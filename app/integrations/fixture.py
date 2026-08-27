"""Deterministic operations adapter for local development and CI."""

from __future__ import annotations

import re

from app.integrations.base import IntegrationError
from app.models import KnowledgeDocument, LogEvent, ServiceHealth
from app.tools.data import KNOWLEDGE_DOCUMENTS, LOG_EVENTS, SERVICE_HEALTH

STOPWORDS = {
    "a",
    "after",
    "and",
    "description",
    "for",
    "in",
    "incident",
    "is",
    "of",
    "on",
    "p1",
    "p2",
    "p3",
    "p4",
    "service",
    "severity",
    "the",
    "to",
    "with",
}


class FixtureOperationsAdapter:
    def __init__(
        self,
        snapshots: dict[str, ServiceHealth] | None = None,
        events: list[LogEvent] | None = None,
        documents: list[KnowledgeDocument] | None = None,
    ) -> None:
        self.snapshots = snapshots if snapshots is not None else SERVICE_HEALTH
        self.events = events if events is not None else LOG_EVENTS
        self.documents = documents if documents is not None else KNOWLEDGE_DOCUMENTS

    def get_service_health(self, service: str) -> ServiceHealth:
        try:
            return self.snapshots[service]
        except KeyError as exc:
            raise IntegrationError(f"unknown service: {service}") from exc

    def query_error_logs(self, service: str, limit: int) -> list[LogEvent]:
        events = [
            event
            for event in self.events
            if event.service == service and event.level.upper() in {"ERROR", "WARNING"}
        ]
        return events[:limit]

    def search_knowledge(self, query: str, limit: int) -> list[KnowledgeDocument]:
        terms = {
            term
            for term in re.findall(r"[a-z0-9]+", query.lower())
            if term not in STOPWORDS and len(term) > 1
        }
        ranked: list[tuple[int, KnowledgeDocument]] = []
        for document in self.documents:
            title_tokens = set(re.findall(r"[a-z0-9]+", document.title.lower()))
            content_tokens = set(re.findall(r"[a-z0-9]+", document.content.lower()))
            tag_tokens = {tag.lower() for tag in document.tags}
            score = (
                3 * len(terms & tag_tokens)
                + 2 * len(terms & title_tokens)
                + len(terms & content_tokens)
            )
            if score >= 2:
                ranked.append((score, document))

        ranked.sort(key=lambda item: item[0], reverse=True)
        return [document for _, document in ranked[:limit]]
