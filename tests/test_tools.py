import pytest

from app.models import Severity
from app.tools.base import ToolError
from app.tools.health import ServiceHealthTool
from app.tools.knowledge import KnowledgeSearchTool
from app.tools.logs import ErrorLogTool
from app.tools.tickets import TicketDraftTool


def test_knowledge_search_ranks_matching_document() -> None:
    results = KnowledgeSearchTool().run("order service 502 release")

    assert results
    assert results[0].document_id == "sop-502-release"


def test_knowledge_search_does_not_return_sop_matching_only_severity() -> None:
    results = KnowledgeSearchTool().run(
        "Incident: Order service returns 502 Severity: P1 Description: errors after release"
    )

    assert [document.document_id for document in results] == ["sop-502-release"]


def test_knowledge_search_rejects_empty_query() -> None:
    with pytest.raises(ToolError, match="query"):
        KnowledgeSearchTool().run(" ")


def test_health_tool_returns_snapshot() -> None:
    health = ServiceHealthTool().run("order-service")

    assert health.status == "degraded"
    assert health.error_rate > 0.1


def test_health_tool_rejects_unknown_service() -> None:
    with pytest.raises(ToolError, match="unknown service"):
        ServiceHealthTool().run("missing-service")


def test_error_log_tool_filters_by_service_and_level() -> None:
    events = ErrorLogTool().run("order-service")

    assert len(events) == 2
    assert all(event.level == "ERROR" for event in events)


def test_ticket_tool_requires_human_approval() -> None:
    ticket = TicketDraftTool().run(
        title="Investigate order service 502",
        description="Error rate increased after a release.",
        service="order-service",
        severity="P1",
        evidence=["health.error_rate=0.184"],
    )

    assert ticket.severity is Severity.P1
    assert ticket.requires_human_approval is True


def test_ticket_tool_rejects_missing_evidence() -> None:
    with pytest.raises(ToolError, match="evidence"):
        TicketDraftTool().run(
            title="Investigate order service 502",
            description="Error rate increased after a release.",
            service="order-service",
            severity="P1",
            evidence=[],
        )
