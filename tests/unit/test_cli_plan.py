"""Unit tests for CLI 'nova plan' Command (Suite 26.4)."""

import argparse
from pathlib import Path
import pytest
from nova.cli.main import build_parser
from nova.cli.plan_cmd import run_plan_command
from nova.model.mock import MockProvider


@pytest.mark.asyncio
async def test_cli_plan_dry_run(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    # Arrange
    parser = build_parser()
    args = parser.parse_args(["plan", "Research quantum computing", "--dry-run", "--workspace-dir", str(tmp_path)])
    mock_provider = MockProvider(
        default_response="""[
            {
                "step_id": "step_1",
                "title": "Search quantum computing",
                "tool_name": "filesystem_read",
                "tool_parameters": {"path": "info.txt"},
                "thought": "Investigate query",
                "dependencies": []
            }
        ]"""
    )

    # Act
    exit_code = await run_plan_command(args, provider=mock_provider)
    captured = capsys.readouterr()

    # Assert
    assert exit_code == 0
    assert "PlanDAG" in captured.out
    assert "DRY-RUN COMPLETE" in captured.out


@pytest.mark.asyncio
async def test_cli_plan_json_output(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    # Arrange
    parser = build_parser()
    args = parser.parse_args(["plan", "Audit workspace security", "--dry-run", "--json", "--workspace-dir", str(tmp_path)])
    mock_provider = MockProvider()

    # Act
    exit_code = await run_plan_command(args, provider=mock_provider)
    captured = capsys.readouterr()

    # Assert
    assert exit_code == 0
    assert '"plan_id":' in captured.out
    assert '"goal": "Audit workspace security"' in captured.out


@pytest.mark.asyncio
async def test_cli_plan_empty_goal(capsys: pytest.CaptureFixture[str]) -> None:
    # Arrange
    args = argparse.Namespace(goal="   ", dry_run=False, interactive=False, max_steps=5, json=False, workspace_dir=".")

    # Act
    exit_code = await run_plan_command(args)
    captured = capsys.readouterr()

    # Assert
    assert exit_code == 1
    assert "A non-empty goal string is required" in captured.err
