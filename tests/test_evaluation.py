from pathlib import Path

from app.evaluation import evaluate, load_scenarios


def test_demo_evaluation_has_reproducible_baseline() -> None:
    scenarios = load_scenarios(Path("evaluation/scenarios.json"))

    report = evaluate(scenarios)

    assert report.total_cases == 3
    assert report.passed_cases == 3
    assert report.task_completion_rate == 1.0
    assert report.tool_selection_accuracy == 1.0
    assert report.tool_execution_success_rate == 8 / 9
