from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models import Incident, Severity


def test_incident_accepts_valid_data() -> None:
    incident = Incident(
        incident_id="INC-1001",
        title="Order API returns 502",
        description="Several users cannot place orders.",
        service="order-service",
        severity=Severity.P1,
        created_at=datetime.now(timezone.utc),
    )

    assert incident.service == "order-service"
    assert incident.severity is Severity.P1


def test_incident_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Incident(
            incident_id="INC-1001",
            title="Order API returns 502",
            description="Several users cannot place orders.",
            service="order-service",
            created_at=datetime.now(timezone.utc),
            unexpected="not allowed",
        )
