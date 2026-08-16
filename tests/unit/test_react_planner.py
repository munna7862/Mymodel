"""Unit tests for ReActPlanner and Dynamic Replanning Engine (Suite 26.1)."""

import pytest
from nova.agent.react_planner import ReActPlanner
from nova.agent.schemas import CyclicPlanError, PlanDAG, PlanStep, StepStatus, ThoughtTrace
from nova.model.mock import MockProvider
from nova.tools.filesystem import ReadFileTool, WriteFileTool
from nova.tools.registry import ToolRegistry


@pytest.fixture
def populated_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(ReadFileTool())
    registry.register(WriteFileTool())
    return registry


@pytest.mark.asyncio
async def test_react_planner_linear_goal(populated_tool_registry: ToolRegistry) -> None:
    # Arrange
    mock_provider = MockProvider(
        default_response="""[
            {
                "step_id": "step_1",
                "title": "Read source configuration",
                "tool_name": "filesystem_read",
                "tool_parameters": {"path": "config.json"},
                "thought": "Need to read configuration to proceed.",
                "expected_output": "Configuration JSON string",
                "dependencies": []
            },
            {
                "step_id": "step_2",
                "title": "Write destination output",
                "tool_name": "filesystem_write",
                "tool_parameters": {"path": "output.txt", "content": "{{step_1.output}}"},
                "thought": "Save processed output based on step 1.",
                "expected_output": "File written confirmation",
                "dependencies": ["step_1"]
            }
        ]"""
    )
    planner = ReActPlanner(provider=mock_provider, tool_registry=populated_tool_registry)

    # Act
    plan = await planner.plan_goal("Process configuration and write output")

    # Assert
    assert len(plan.steps) == 2
    assert "step_1" in plan.steps
    assert "step_2" in plan.steps
    assert plan.steps["step_1"].dependencies == []
    assert plan.steps["step_2"].dependencies == ["step_1"]
    assert plan.steps["step_1"].thought_trace is not None
    assert plan.steps["step_1"].thought_trace.action == "filesystem_read"
    assert plan.steps["step_2"].thought_trace.thought == "Save processed output based on step 1."


@pytest.mark.asyncio
async def test_react_planner_branching_dag(populated_tool_registry: ToolRegistry) -> None:
    # Arrange
    mock_provider = MockProvider(
        default_response="""[
            {
                "step_id": "step_A",
                "title": "Fetch dataset A",
                "tool_name": "filesystem_read",
                "tool_parameters": {"path": "a.txt"},
                "thought": "Fetch first component",
                "dependencies": []
            },
            {
                "step_id": "step_B",
                "title": "Fetch dataset B",
                "tool_name": "filesystem_read",
                "tool_parameters": {"path": "b.txt"},
                "thought": "Fetch second component",
                "dependencies": []
            },
            {
                "step_id": "step_C",
                "title": "Merge datasets",
                "tool_name": "filesystem_write",
                "tool_parameters": {"path": "merged.txt", "content": "Merged data"},
                "thought": "Combine results from A and B",
                "dependencies": ["step_A", "step_B"]
            }
        ]"""
    )
    planner = ReActPlanner(provider=mock_provider, tool_registry=populated_tool_registry)

    # Act
    plan = await planner.plan_goal("Merge two datasets")

    # Assert
    assert len(plan.steps) == 3
    layers = plan.topological_sort()
    assert len(layers) == 2
    assert set(layers[0]) == {"step_A", "step_B"}
    assert layers[1] == ["step_C"]


@pytest.mark.asyncio
async def test_react_planner_dynamic_replanning(populated_tool_registry: ToolRegistry) -> None:
    # Arrange
    planner = ReActPlanner(tool_registry=populated_tool_registry)
    initial_dag = PlanDAG(plan_id="plan_test_replan", goal="Perform resilient task")
    step1 = PlanStep(
        step_id="step_1",
        title="Initial operation",
        tool_name="filesystem_read",
        tool_parameters={"path": "missing.txt"},
        dependencies=[],
        status=StepStatus.COMPLETED,
        output="File not found error",
    )
    step2 = PlanStep(
        step_id="step_2",
        title="Downstream operation",
        tool_name="filesystem_write",
        tool_parameters={"path": "out.txt", "content": "{{step_1.output}}"},
        dependencies=["step_1"],
        status=StepStatus.PENDING,
    )
    initial_dag.steps = {"step_1": step1, "step_2": step2}

    # Act
    revised_dag = await planner.replan(
        current_plan=initial_dag,
        failed_step_id="step_1",
        actual_output="FileNotFoundError",
        error_message="File 'missing.txt' does not exist.",
    )

    # Assert
    assert revised_dag.plan_id != initial_dag.plan_id
    assert "recovery_step_1" in revised_dag.steps
    assert "recovery_step_1" in revised_dag.steps["step_2"].dependencies


@pytest.mark.asyncio
async def test_react_planner_heuristic_fallback(populated_tool_registry: ToolRegistry) -> None:
    # Arrange
    mock_provider = MockProvider(default_response="Not valid JSON text output")
    planner = ReActPlanner(provider=mock_provider, tool_registry=populated_tool_registry)

    # Act
    plan = await planner.plan_goal("Investigate quantum computing advances")

    # Assert
    assert len(plan.steps) >= 2
    assert plan.validate_acyclic() is True
    assert any("search" in s.title.lower() or "read" in s.title.lower() for s in plan.steps.values())
