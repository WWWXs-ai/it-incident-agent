"""Service health lookup tool."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.integrations import FixtureOperationsAdapter, IntegrationError, OperationsAdapter
from app.models import ServiceHealth
from app.tools.base import Tool, ToolError


class ServiceHealthArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: str = Field(min_length=1, max_length=100)


class ServiceHealthTool(Tool):
    name = "get_service_health"
    description = "Read the current health snapshot for a named service."
    arguments_model = ServiceHealthArguments

    def __init__(self, adapter: OperationsAdapter | None = None) -> None:
        self.adapter = adapter or FixtureOperationsAdapter()

    def run(self, service: str, **_: Any) -> ServiceHealth:
        if not service or not service.strip():
            raise ToolError("service must not be empty")
        try:
            return self.adapter.get_service_health(service)
        except IntegrationError as exc:
            raise ToolError(str(exc)) from exc
