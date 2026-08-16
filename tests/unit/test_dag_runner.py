"""Unit tests for ToolDAGRunner, Concurrency & Rollback Integration (Suite 26.2)."""

from pathlib import Path
import pytest
from nova.agent.circuit_breaker import LoopCircuitBreaker
from nova.agent.dag_runner import ToolDAGRunner
from nova.agent.schemas import PlanDAG, PlanStep, StepStatus
from nova.agent.snapshot_manager import WorkspaceSnapshotManager
from nova.tools.filesystem import ReadFileTool, WriteFileTool
from nova.tools.registry import BaseTool, ToolRegistry


class SlowEchoTool(BaseTool):
    """Mock async tool for testing parallel execution."""
    name = "slow_echo"
    description = "Echo back payload"

    def run(self, message: str = "") -> str:
        return f"Echo: {message}"


class FailingTool(BaseTool):
    """Mock tool that always throws an error."""
    name = "failing_tool"
    description = "Always fails"

    def run(self, **kwargs: object) -> str:
        raise RuntimeError("Simulated internal tool crash")


@pytest.fixture
def test_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(ReadFileTool())
    registry.register(WriteFileTool())
    registry.register(SlowEchoTool())
    registry.register(FailingTool())
    return registry


@pytest.mark.asyncio
async def test_dag_runner_sequential_execution(tmp_path: Path) -> None:
    # Arrange
    workspace_dir = tmp_path / "ws"
    workspace_dir.mkdir()
    file_a = workspace_dir / "input.txt"
    file_a.write_text("Alpha Content", encoding="utf-8")

    registry = ToolRegistry()
    registry.register(ReadFileTool(workspace_root=workspace_dir))
    registry.register(WriteFileTool(workspace_root=workspace_dir))

    plan = PlanDAG(plan_id="plan_seq", goal="Sequential execution test")
    step1 = PlanStep(
        step_id="step_1",
        title="Read Alpha",
        tool_name="filesystem_read",
        tool_parameters={"path": "input.txt"},
        dependencies=[],
    )
    step2 = PlanStep(
        step_id="step_2",
        title="Write Output",
        tool_name="filesystem_write",
        tool_parameters={"path": "output.txt", "content": "Processed: {{step_1.output.content}}"},
        dependencies=["step_1"],
    )
    plan.steps = {"step_1": step1, "step_2": step2}

    runner = ToolDAGRunner(tool_registry=registry)

    # Act
    result = await runner.execute(plan)

    # Assert
    assert result.status == "completed"
    assert result.executed_steps == 2
    assert (workspace_dir / "output.txt").exists()
    assert (workspace_dir / "output.txt").read_text(encoding="utf-8") == "Processed: Alpha Content"


@pytest.mark.asyncio
async def test_dag_runner_parallel_concurrency(test_tool_registry: ToolRegistry) -> None:
    # Arrange
    plan = PlanDAG(plan_id="plan_parallel", goal="Parallel execution test")
    step1 = PlanStep(
        step_id="step_p1",
        title="Parallel 1",
        tool_name="slow_echo",
        tool_parameters={"message": "P1"},
        dependencies=[],
    )
    step2 = PlanStep(
        step_id="step_p2",
        title="Parallel 2",
        tool_name="slow_echo",
        tool_parameters={"message": "P2"},
        dependencies=[],
    )
    step3 = PlanStep(
        step_id="step_join",
        title="Join",
        tool_name="slow_echo",
        tool_parameters={"message": "Joined"},
        dependencies=["step_p1", "step_p2"],
    )
    plan.steps = {"step_p1": step1, "step_p2": step2, "step_join": step3}

    runner = ToolDAGRunner(tool_registry=test_tool_registry, concurrency_limit=2)

    # Act
    result = await runner.execute(plan)

    # Assert
    assert result.status == "completed"
    assert result.executed_steps == 3
    assert "step_join" in result.step_outputs


@pytest.mark.asyncio
async def test_dag_runner_failure_rollback(tmp_path: Path) -> None:
    # Arrange
    workspace_dir = tmp_path / "ws"
    workspace_dir.mkdir()
    clean_file = workspace_dir / "clean.txt"
    clean_file.write_text("Clean Baseline", encoding="utf-8")

    registry = ToolRegistry()
    registry.register(ReadFileTool(workspace_root=workspace_dir))
    registry.register(WriteFileTool(workspace_root=workspace_dir))
    registry.register(FailingTool())

    snapshot_mgr = WorkspaceSnapshotManager(workspace_root=workspace_dir)

    plan = PlanDAG(plan_id="plan_fail_rollback", goal="Rollback on error test")
    step1 = PlanStep(
        step_id="step_write",
        title="Create temporary file",
        tool_name="filesystem_write",
        tool_parameters={"path": "temp.txt", "content": "Should be cleaned"},
        dependencies=[],
    )
    step2 = PlanStep(
        step_id="step_fail",
        title="Trigger crash",
        tool_name="failing_tool",
        tool_parameters={},
        dependencies=["step_write"],
    )
    plan.steps = {"step_write": step1, "step_fail": step2}

    runner = ToolDAGRunner(
        tool_registry=registry,
        snapshot_manager=snapshot_mgr,
        enable_rollback_on_failure=True,
    )

    # Act
    result = await runner.execute(plan)

    # Assert
    assert result.status == "rolled_back"
    assert result.rollback_occurred is True
    # Verify created file was unlinked by rollback
    assert not (workspace_dir / "temp.txt").exists()
    assert clean_file.read_text(encoding="utf-8") == "Clean Baseline"
