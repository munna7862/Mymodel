"""End-to-End Integration Tests for ReAct DAG Execution Pipeline (Suite 26.5)."""

from pathlib import Path
import pytest
from nova.agent.dag_runner import ToolDAGRunner
from nova.agent.react_planner import ReActPlanner
from nova.agent.snapshot_manager import WorkspaceSnapshotManager
from nova.model.mock import MockProvider
from nova.orchestrator.mission import MissionStatus, ResearchMissionRunner
from nova.tools.filesystem import ListDirectoryTool, ReadFileTool, WriteFileTool
from nova.tools.policy import ToolPolicyEngine
from nova.tools.registry import ToolRegistry
from nova.tools.web import WebSearchTool


@pytest.fixture
def integrated_tool_registry() -> ToolRegistry:
    policy = ToolPolicyEngine()
    registry = ToolRegistry(policy_engine=policy)
    registry.register(ListDirectoryTool())
    registry.register(ReadFileTool())
    registry.register(WriteFileTool())
    registry.register(WebSearchTool())
    return registry


@pytest.mark.asyncio
async def test_end_to_end_react_planning_and_execution(
    tmp_path: Path,
) -> None:
    # Arrange
    workspace_dir = tmp_path / "ws_e2e"
    workspace_dir.mkdir()
    data_file = workspace_dir / "input_data.json"
    data_file.write_text('{"project": "Nova 2.0", "phase": 18}', encoding="utf-8")

    registry = ToolRegistry()
    registry.register(ListDirectoryTool(workspace_root=workspace_dir))
    registry.register(ReadFileTool(workspace_root=workspace_dir))
    registry.register(WriteFileTool(workspace_root=workspace_dir))
    registry.register(WebSearchTool())

    mock_provider = MockProvider(
        default_response="""[
            {
                "step_id": "step_read",
                "title": "Read input data",
                "tool_name": "filesystem_read",
                "tool_parameters": {"path": "input_data.json"},
                "thought": "Read input file to parse status",
                "dependencies": []
            },
            {
                "step_id": "step_write",
                "title": "Write finalized summary",
                "tool_name": "filesystem_write",
                "tool_parameters": {"path": "output_summary.txt", "content": "Summary generated from {{step_read.output.content}}"},
                "thought": "Save synthesis to output file",
                "dependencies": ["step_read"]
            }
        ]"""
    )

    planner = ReActPlanner(provider=mock_provider, tool_registry=registry)
    plan = await planner.plan_goal("Process input data and create summary")

    snapshot_mgr = WorkspaceSnapshotManager(
        workspace_root=workspace_dir,
        audit_log_path=workspace_dir / "data" / "security" / "tool_audit.log",
    )
    runner = ToolDAGRunner(
        tool_registry=registry,
        snapshot_manager=snapshot_mgr,
        planner=planner,
        enable_rollback_on_failure=True,
    )

    # Act
    result = await runner.execute(plan)

    # Assert
    assert result.status == "completed"
    assert result.executed_steps == 2
    assert result.rollback_occurred is False
    assert (workspace_dir / "output_summary.txt").exists()
    assert "Nova 2.0" in (workspace_dir / "output_summary.txt").read_text(encoding="utf-8")

    # Verify audit log was created
    audit_file = workspace_dir / "data" / "security" / "tool_audit.log"
    assert audit_file.exists()
    assert "completed" in audit_file.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_end_to_end_research_mission_react_integration(
    integrated_tool_registry: ToolRegistry,
) -> None:
    # Arrange
    mock_provider = MockProvider(
        default_response="Mission synthesized findings with ReAct execution."
    )
    runner = ResearchMissionRunner(
        provider=mock_provider,
        tool_registry=integrated_tool_registry,
    )

    # Act
    mission_res = await runner.execute_react_mission(
        goal="Autonomous research on ReAct multi-step planning",
        max_steps=4,
    )

    # Assert
    assert mission_res.status == MissionStatus.COMPLETED
    assert mission_res.confidence_score == 0.0  # Execution alone cannot verify claims
    assert mission_res.steps_completed >= 1
    assert "ReAct" in mission_res.synthesis_report
