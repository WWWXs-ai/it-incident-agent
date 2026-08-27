"""Tool discovery, validation, execution, and policy enforcement."""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import date, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel

from app.tools.base import Tool, ToolError, ToolRisk


class ToolNotFoundError(ToolError):
    pass


class ToolPolicyError(ToolError):
    pass


def to_jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return {key: to_jsonable(item) for key, item in value.model_dump().items()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    return value


class ToolRegistry:
    def __init__(self, tools: Iterable[Tool] = ()) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise ToolNotFoundError(f"tool is not registered: {name}") from exc

    def definitions(self) -> list[dict[str, Any]]:
        return [tool.definition() for tool in self._tools.values()]

    def invoke(self, name: str, arguments: dict[str, Any], allow_write: bool = False) -> Any:
        tool = self.get(name)
        if tool.risk is ToolRisk.DESTRUCTIVE:
            raise ToolPolicyError(f"destructive tool is blocked: {name}")
        if tool.risk is ToolRisk.WRITE_DRAFT and not allow_write:
            raise ToolPolicyError(f"write tool requires explicit permission: {name}")
        return tool.invoke(arguments)

    def invoke_json(self, name: str, arguments: dict[str, Any], allow_write: bool = False) -> str:
        result = self.invoke(name, arguments, allow_write=allow_write)
        return json.dumps(to_jsonable(result), ensure_ascii=True, sort_keys=True)

    def __len__(self) -> int:
        return len(self._tools)
