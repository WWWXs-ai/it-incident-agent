from app.agents import AgentRunStatus, ReActAgent
from app.llm import DemoIncidentLLMClient
from app.tools import ErrorLogTool, KnowledgeSearchTool, ServiceHealthTool, ToolRegistry


def test_demo_model_runs_complete_evidence_gathering_flow() -> None:
    agent = ReActAgent(
        llm=DemoIncidentLLMClient(),
        registry=ToolRegistry([ServiceHealthTool(), ErrorLogTool(), KnowledgeSearchTool()]),
        system_prompt="Collect evidence and require human review.",
    )

    result = agent.run("Diagnose 502 errors in order-service after a release")

    assert result.status is AgentRunStatus.COMPLETED
    assert [execution.tool_name for execution in result.tool_executions] == [
        "get_service_health",
        "query_error_logs",
        "search_knowledge",
    ]
    assert "human review" in result.final_answer
