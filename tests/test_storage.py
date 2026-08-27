from pathlib import Path

import pytest

from app.audit import AuditEvent
from app.models import DiagnosisReport, Incident
from app.storage import InvestigationNotFoundError, InvestigationRepository


def make_report() -> DiagnosisReport:
    incident = Incident(
        incident_id="INV-TEST",
        title="Order service errors",
        description="The service returns HTTP 502 errors.",
        service="order-service",
    )
    return DiagnosisReport(
        investigation_id="INV-TEST",
        incident=incident,
        summary="Investigate the release.",
        tool_calls=3,
        status="completed",
    )


def test_repository_persists_report_and_audit(tmp_path: Path) -> None:
    repository = InvestigationRepository(tmp_path / "incident.db")
    repository.initialize()
    report = make_report()
    event = AuditEvent(sequence=1, event_type="run_started")

    repository.save(report, [event])

    assert repository.get("INV-TEST") == report
    assert repository.list() == [report]
    assert repository.get_audit_events("INV-TEST")[0].event_type == "run_started"
    assert repository.ping() is True


def test_repository_finds_idempotent_result(tmp_path: Path) -> None:
    repository = InvestigationRepository(tmp_path / "incident.db")
    repository.initialize()
    report = make_report()
    repository.save(report, [], idempotency_key="retry-1", request_hash="hash-1")

    stored = repository.find_by_idempotency_key("retry-1")

    assert stored is not None
    assert stored[0] == report
    assert stored[1] == "hash-1"


def test_repository_raises_for_unknown_investigation(tmp_path: Path) -> None:
    repository = InvestigationRepository(tmp_path / "incident.db")
    repository.initialize()

    with pytest.raises(InvestigationNotFoundError):
        repository.get("missing")
