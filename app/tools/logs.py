"""Application log query tool."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.integrations import FixtureOperationsAdapter, IntegrationError, OperationsAdapter
from app.models import LogEvent
from app.tools.base import Tool, ToolError


class ErrorLogArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=20, ge=1, le=100)


class ErrorLogTool(Tool):
    name = "query_error_logs"
    description = "Return error and warning log events for a named service."
    arguments_model = ErrorLogArguments

    def __init__(self, adapter: OperationsAdapter | None = None) -> None:
        self.adapter = adapter or FixtureOperationsAdapter()

    def run(self, service: str, limit: int = 20, **_: Any) -> list[LogEvent]:
        if not service or not service.strip():
            raise ToolError("service must not be empty")
        if limit < 1 or limit > 100:
            raise ToolError("limit must be between 1 and 100")
        try:
            return self.adapter.query_error_logs(service, limit)
        except IntegrationError as exc:
            raise ToolError(str(exc)) from exc
