"""Domain models shared by tools, agents, and API layers.

These models intentionally contain no LLM or persistence logic. They describe
the contracts between modules.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Severity(str, Enum):
    """Operational impact of an incident."""

    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class IncidentStatus(str, Enum):
    """Lifecycle state of an incident."""

    OPEN = "open"
    INVESTIGATING = "investigating"
    RESOLVED = "resolved"


def utc_now() -> datetime:
    """Return an aware UTC timestamp."""

    return datetime.now(timezone.utc)


class Incident(StrictModel):
    """A user-reported operational problem."""

    incident_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    service: str = Field(min_length=1)
    severity: Severity = Severity.P3
    status: IncidentStatus = IncidentStatus.OPEN
    created_at: datetime = Field(default_factory=utc_now)


class ServiceHealth(StrictModel):
    """A point-in-time health snapshot for a service."""

    service: str = Field(min_length=1)
    status: str = Field(min_length=1)
    error_rate: float = Field(ge=0, le=1)
    latency_ms: float = Field(ge=0)
    checked_at: datetime
    active_release: str | None = None


class LogEvent(StrictModel):
    """A normalized application log event."""

    timestamp: datetime
    service: str = Field(min_length=1)
    level: str = Field(min_length=1)
    message: str = Field(min_length=1)
    trace_id: str | None = None


class KnowledgeDocument(StrictModel):
    """A small knowledge-base document used by the local search tool."""

    document_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    content: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)


class TicketDraft(StrictModel):
    """A proposed escalation ticket; it is not submitted automatically."""

    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    service: str = Field(min_length=1)
    severity: Severity
    evidence: list[str] = Field(min_length=1)
    requires_human_approval: bool = True


class DiagnosisRequest(StrictModel):
    """Input accepted by the diagnosis service and HTTP API."""

    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=5000)
    service: str = Field(min_length=1, max_length=100)
    severity: Severity = Severity.P3


class EvidenceItem(StrictModel):
    """Evidence collected from one deterministic tool invocation."""

    source: str
    summary: str


class DiagnosisReport(StrictModel):
    """Persistable result returned to API consumers."""

    investigation_id: str
    incident: Incident
    summary: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    tool_calls: int = Field(ge=0)
    status: str
    requires_human_review: bool = True
    created_at: datetime = Field(default_factory=utc_now)
