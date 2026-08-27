"""Common interface for tools exposed to the Agent runtime."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

from pydantic import BaseModel, ValidationError


class ToolError(RuntimeError):
    """Raised when a tool cannot complete a valid request."""


class ToolRisk(str, Enum):
    READ_ONLY = "read_only"
    WRITE_DRAFT = "write_draft"
    DESTRUCTIVE = "destructive"


class EmptyArguments(BaseModel):
    pass


class Tool(ABC):
    """Validated tool contract exposed to the model and runtime."""

    name: str
    description: str
    arguments_model: type[BaseModel] = EmptyArguments
    risk: ToolRisk = ToolRisk.READ_ONLY
    requires_approval: bool = False

    def definition(self) -> dict[str, Any]:
        schema = self.arguments_model.model_json_schema()
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": schema.get("properties", {}),
                    "required": schema.get("required", []),
                    "additionalProperties": False,
                },
            },
        }

    def invoke(self, arguments: dict[str, Any]) -> Any:
        try:
            validated = self.arguments_model.model_validate(arguments)
        except ValidationError as exc:
            raise ToolError(f"invalid arguments for {self.name}: {exc}") from exc
        return self.run(**validated.model_dump())

    @abstractmethod
    def run(self, **kwargs: Any) -> Any:
        """Execute the tool with validated keyword arguments."""
