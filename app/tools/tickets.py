"""Human-approved escalation ticket tool."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models import Severity, TicketDraft
from app.tools.base import Tool, ToolError, ToolRisk


class TicketDraftArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=5000)
    service: str = Field(min_length=1, max_length=100)
    severity: Severity
    evidence: list[str] = Field(min_length=1, max_length=50)


class TicketDraftTool(Tool):
    name = "create_ticket_draft"
    description = "Create a human-reviewable incident escalation draft."
    arguments_model = TicketDraftArguments
    risk = ToolRisk.WRITE_DRAFT
    requires_approval = True

    def run(
        self,
        title: str,
        description: str,
        service: str,
        severity: str,
        evidence: list[str],
        **_: Any,
    ) -> TicketDraft:
        if not title.strip() or not description.strip() or not service.strip():
            raise ToolError("title, description, and service must not be empty")
        if not evidence:
            raise ToolError("at least one evidence item is required")
        try:
            parsed_severity = Severity(severity)
        except ValueError as exc:
            raise ToolError(f"invalid severity: {severity}") from exc

        return TicketDraft(
            title=title,
            description=description,
            service=service,
            severity=parsed_severity,
            evidence=evidence,
        )
