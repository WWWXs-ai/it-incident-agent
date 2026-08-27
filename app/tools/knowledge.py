"""Knowledge search tool backed by the configured operations adapter."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.integrations import FixtureOperationsAdapter, IntegrationError, OperationsAdapter
from app.models import KnowledgeDocument
from app.tools.base import Tool, ToolError


class KnowledgeSearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=3, ge=1, le=10)


class KnowledgeSearchTool(Tool):
    name = "search_knowledge"
    description = "Search incident SOPs and historical guidance by keyword."
    arguments_model = KnowledgeSearchArguments

    def __init__(self, adapter: OperationsAdapter | None = None) -> None:
        self.adapter = adapter or FixtureOperationsAdapter()

    def run(self, query: str, limit: int = 3, **_: Any) -> list[KnowledgeDocument]:
        if not query or not query.strip():
            raise ToolError("query must not be empty")
        if limit < 1 or limit > 10:
            raise ToolError("limit must be between 1 and 10")

        try:
            return self.adapter.search_knowledge(query, limit)
        except IntegrationError as exc:
            raise ToolError(str(exc)) from exc
