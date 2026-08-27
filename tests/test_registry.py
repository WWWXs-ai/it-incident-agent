import pytest

from app.tools import ServiceHealthTool, TicketDraftTool, ToolPolicyError, ToolRegistry
from app.tools.base import ToolError


def test_registry_exposes_openai_function_schema() -> None:
    registry = ToolRegistry([ServiceHealthTool()])

    definition = registry.definitions()[0]
    function = definition["function"]
    assert function["name"] == "get_service_health"
    assert function["parameters"]["required"] == ["service"]
    assert function["parameters"]["additionalProperties"] is False


def test_registry_validates_arguments_before_execution() -> None:
    registry = ToolRegistry([ServiceHealthTool()])

    with pytest.raises(ToolError, match="invalid arguments"):
        registry.invoke("get_service_health", {"unknown": "value"})


def test_registry_blocks_write_tool_without_permission() -> None:
    registry = ToolRegistry([TicketDraftTool()])

    with pytest.raises(ToolPolicyError, match="explicit permission"):
        registry.invoke(
            "create_ticket_draft",
            {
                "title": "Investigate 502 errors",
                "description": "Evidence suggests a release regression.",
                "service": "order-service",
                "severity": "P1",
                "evidence": ["error_rate=0.184"],
            },
        )


def test_registry_rejects_duplicate_tool_names() -> None:
    with pytest.raises(ValueError, match="already registered"):
        ToolRegistry([ServiceHealthTool(), ServiceHealthTool()])
