from app.agents import AgentRunStatus, ReActAgent
from app.llm import FakeLLMClient, LLMResponse, ToolCall
from app.tools import ServiceHealthTool, TicketDraftTool, ToolRegistry


def build_agent(responses, **kwargs) -> ReActAgent:
    return ReActAgent(
        llm=FakeLLMClient(responses),
        registry=ToolRegistry([ServiceHealthTool(), TicketDraftTool()]),
        system_prompt="Collect evidence before answering.",
        **kwargs,
    )


def test_agent_executes_tool_and_returns_final_answer() -> None:
    agent = build_agent(
        [
            LLMResponse(
                tool_calls=[
                    ToolCall(
                        id="call-1",
                        name="get_service_health",
                        arguments={"service": "order-service"},
                    )
                ]
            ),
            LLMResponse(content="The order service is degraded."),
        ]
    )

    result = agent.run("Diagnose order-service")

    assert result.status is AgentRunStatus.COMPLETED
    assert result.tool_executions[0].success is True
    assert any(message.role == "tool" for message in result.messages)
    assert result.audit_events[-1].event_type == "run_completed"


def test_agent_returns_tool_error_to_model_and_can_recover() -> None:
    agent = build_agent(
        [
            LLMResponse(
                tool_calls=[
                    ToolCall(
                        id="call-1",
                        name="get_service_health",
                        arguments={"service": "missing-service"},
                    )
                ]
            ),
            LLMResponse(content="The requested service is unknown; verify its name."),
        ]
    )

    result = agent.run("Diagnose missing-service")

    assert result.status is AgentRunStatus.COMPLETED
    assert result.tool_executions[0].success is False
    assert "unknown service" in result.messages[-2].content


def test_agent_blocks_repeated_identical_calls() -> None:
    repeated = LLMResponse(
        tool_calls=[
            ToolCall(
                id="repeat",
                name="get_service_health",
                arguments={"service": "order-service"},
            )
        ]
    )
    agent = build_agent([repeated, repeated, repeated], max_identical_calls=2)

    result = agent.run("Diagnose order-service")

    assert result.status is AgentRunStatus.POLICY_BLOCKED
    assert len(result.tool_executions) == 2


def test_agent_blocks_ticket_draft_by_default() -> None:
    agent = build_agent(
        [
            LLMResponse(
                tool_calls=[
                    ToolCall(
                        id="ticket-1",
                        name="create_ticket_draft",
                        arguments={
                            "title": "Investigate 502 errors",
                            "description": "Evidence suggests a release regression.",
                            "service": "order-service",
                            "severity": "P1",
                            "evidence": ["error_rate=0.184"],
                        },
                    )
                ]
            ),
            LLMResponse(content="A ticket draft could not be created without approval."),
        ]
    )

    result = agent.run("Create a ticket")

    assert result.tool_executions[0].success is False
    assert "explicit permission" in result.tool_executions[0].error


def test_agent_stops_at_maximum_steps() -> None:
    responses = [
        LLMResponse(
            tool_calls=[
                ToolCall(
                    id=f"call-{number}",
                    name="get_service_health",
                    arguments={"service": "order-service"},
                )
            ]
        )
        for number in range(2)
    ]
    agent = build_agent(responses, max_steps=2, max_identical_calls=3)

    result = agent.run("Diagnose order-service")

    assert result.status is AgentRunStatus.MAX_STEPS


def test_audit_redacts_secret_values() -> None:
    agent = build_agent([LLMResponse(content="Done")])

    result = agent.run("Check token=secret-value")

    assert result.audit_events[0].payload["task"] == "Check token=[REDACTED]"
