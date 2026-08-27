"""Deterministic offline evaluation for the demo agent policy."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from pydantic import BaseModel, Field

from app.agents import AgentRunStatus, ReActAgent
from app.llm import DemoIncidentLLMClient
from app.services.diagnosis import SYSTEM_PROMPT
from app.tools import ErrorLogTool, KnowledgeSearchTool, ServiceHealthTool, ToolRegistry


class EvaluationScenario(BaseModel):
    id: str
    task: str
    expected_tools: list[str]
    minimum_successful_tools: int = Field(ge=0)


class ScenarioResult(BaseModel):
    id: str
    passed: bool
    status: str
    selected_tools: list[str]
    successful_tools: int
    latency_ms: float


class EvaluationReport(BaseModel):
    total_cases: int
    passed_cases: int
    task_completion_rate: float
    tool_selection_accuracy: float
    tool_execution_success_rate: float
    average_latency_ms: float
    scenarios: list[ScenarioResult]


def build_evaluation_agent() -> ReActAgent:
    return ReActAgent(
        llm=DemoIncidentLLMClient(),
        registry=ToolRegistry([ServiceHealthTool(), ErrorLogTool(), KnowledgeSearchTool()]),
        system_prompt=SYSTEM_PROMPT,
        max_steps=8,
    )


def load_scenarios(path: Path) -> list[EvaluationScenario]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [EvaluationScenario.model_validate(item) for item in data]


def evaluate(scenarios: list[EvaluationScenario]) -> EvaluationReport:
    results: list[ScenarioResult] = []
    selected_tool_matches = 0
    successful_tool_calls = 0
    total_tool_calls = 0

    for scenario in scenarios:
        started = time.perf_counter()
        run = build_evaluation_agent().run(scenario.task)
        latency_ms = (time.perf_counter() - started) * 1000
        selected = [execution.tool_name for execution in run.tool_executions]
        successful = sum(execution.success for execution in run.tool_executions)
        selection_matches = selected == scenario.expected_tools
        completed = run.status is AgentRunStatus.COMPLETED
        passed = completed and selection_matches and successful >= scenario.minimum_successful_tools
        selected_tool_matches += int(selection_matches)
        successful_tool_calls += successful
        total_tool_calls += len(run.tool_executions)
        results.append(
            ScenarioResult(
                id=scenario.id,
                passed=passed,
                status=run.status.value,
                selected_tools=selected,
                successful_tools=successful,
                latency_ms=round(latency_ms, 3),
            )
        )

    total = len(results)
    passed_cases = sum(result.passed for result in results)
    return EvaluationReport(
        total_cases=total,
        passed_cases=passed_cases,
        task_completion_rate=passed_cases / total if total else 0,
        tool_selection_accuracy=selected_tool_matches / total if total else 0,
        tool_execution_success_rate=(
            successful_tool_calls / total_tool_calls if total_tool_calls else 0
        ),
        average_latency_ms=(
            sum(result.latency_ms for result in results) / total if total else 0
        ),
        scenarios=results,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deterministic incident-agent evaluation")
    parser.add_argument(
        "--scenarios",
        type=Path,
        default=Path("evaluation/scenarios.json"),
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    report = evaluate(load_scenarios(args.scenarios))
    output = report.model_dump_json(indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(f"{output}\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
