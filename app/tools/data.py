"""Small deterministic fixtures that stand in for enterprise systems."""

from __future__ import annotations

from datetime import datetime, timezone

from app.models import KnowledgeDocument, LogEvent, ServiceHealth


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


KNOWLEDGE_DOCUMENTS = [
    KnowledgeDocument(
        document_id="sop-502-release",
        title="502 errors after a release",
        content=(
            "When a service starts returning 502 errors shortly after a release, "
            "check gateway errors, compare the active release, pause further rollout, "
            "and ask the on-call engineer to approve rollback."
        ),
        tags=["502", "gateway", "release", "rollback"],
    ),
    KnowledgeDocument(
        document_id="sop-db-pool",
        title="Database connection pool exhaustion",
        content=(
            "For database pool exhaustion, inspect connection usage and slow queries. "
            "Do not restart the database automatically; escalate to the database owner."
        ),
        tags=["database", "connection", "pool", "p1"],
    ),
]


SERVICE_HEALTH = {
    "order-service": ServiceHealth(
        service="order-service",
        status="degraded",
        error_rate=0.184,
        latency_ms=920.0,
        checked_at=utc_now(),
        active_release="v2.4.1",
    ),
    "identity-service": ServiceHealth(
        service="identity-service",
        status="healthy",
        error_rate=0.002,
        latency_ms=85.0,
        checked_at=utc_now(),
        active_release="v1.8.0",
    ),
}


LOG_EVENTS = [
    LogEvent(
        timestamp=utc_now(),
        service="order-service",
        level="ERROR",
        message="upstream returned HTTP 502 from payment dependency",
        trace_id="trace-order-001",
    ),
    LogEvent(
        timestamp=utc_now(),
        service="order-service",
        level="ERROR",
        message="gateway timeout while forwarding request",
        trace_id="trace-order-002",
    ),
    LogEvent(
        timestamp=utc_now(),
        service="identity-service",
        level="INFO",
        message="token refresh completed",
        trace_id="trace-identity-001",
    ),
]
