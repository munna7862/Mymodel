"""CLI Plan Command for Autonomous ReAct Multi-Step Tool Planning and DAG Execution."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Optional

from nova.agent.dag_runner import ToolDAGRunner
from nova.agent.react_planner import ReActPlanner
from nova.agent.schemas import PlanStep
from nova.agent.snapshot_manager import WorkspaceSnapshotManager
from nova.model.provider import ModelProvider
from nova.tools.filesystem import (
    ListDirectoryTool,
    ReadFileTool,
    WriteFileTool,
)
from nova.tools.policy import ToolAuditLogger, ToolPolicyEngine
from nova.tools.registry import ToolRegistry
from nova.tools.shell import SandboxedShellTool
from nova.tools.web import HttpRequestTool, WebSearchTool


def build_default_tool_registry(workspace_root: Path = Path('.')) -> ToolRegistry:
    """Instantiate and populate default sandboxed tool registry."""
    policy = ToolPolicyEngine(
        audit_logger=ToolAuditLogger(workspace_root / "data/security/tool_audit.log")
    )
    registry = ToolRegistry(policy_engine=policy)
    registry.register(ListDirectoryTool(workspace_root=workspace_root))
    registry.register(ReadFileTool(workspace_root=workspace_root))
    registry.register(WriteFileTool(workspace_root=workspace_root))
    registry.register(SandboxedShellTool(workspace_root=workspace_root))
    registry.register(WebSearchTool())
    registry.register(HttpRequestTool())
    return registry


async def run_plan_command(
    args: argparse.Namespace,
    provider: Optional[ModelProvider] = None,
) -> int:
    """Execute 'nova plan' CLI subcommand."""
    goal = getattr(args, "goal", "").strip()
    if not goal:
        print("[ERROR] A non-empty goal string is required.", file=sys.stderr)
        return 1

    dry_run = getattr(args, "dry_run", False)
    interactive = getattr(args, "interactive", False)
    max_steps = getattr(args, "max_steps", 10)
    as_json = getattr(args, "json", False)
    workspace_dir = Path(getattr(args, "workspace_dir", ".")).resolve()
    if not workspace_dir.is_dir():
        print("[ERROR] Select an existing workspace directory.", file=sys.stderr)
        return 1

    # Initialize tools & planner
    try:
        tool_registry = build_default_tool_registry(workspace_dir)
    except OSError as exc:
        print(f"[ERROR] Could not initialize the workspace audit log: {exc}", file=sys.stderr)
        return 1
    planner = ReActPlanner(
        provider=provider,
        tool_registry=tool_registry,
        max_steps=max_steps,
    )

    if not as_json:
        print(f"\n[NOVA PLANNER] Decomposing Goal: '{goal}'...")

    plan = await planner.plan_goal(goal=goal)

    if dry_run:
        if as_json:
            print(json.dumps(plan.model_dump(), indent=2, default=str))
        else:
            print("\n" + plan.render_ascii() + "\n")
            print("[DRY-RUN COMPLETE] Plan generated without executing tool actions.\n")
        return 0

    if not as_json:
        print("\n" + plan.render_ascii() + "\n")

    # Interactive Step Callback
    async def interactive_confirm(step: PlanStep) -> bool:
        if not interactive:
            return True
        prompt_str = (
            f"\n[INTERACTIVE APPROVAL] Execute {step.step_id} - '{step.title}'\n"
            f" Tool:       {step.tool_name}\n"
            f" Parameters: {json.dumps(step.tool_parameters)}\n"
            f" Thought:    {step.thought_trace.thought if step.thought_trace else 'None'}\n"
            f" Approve execution? [Y/n]: "
        )
        try:
            user_choice = input(prompt_str).strip().lower()
            return user_choice in ("", "y", "yes")
        except (KeyboardInterrupt, EOFError):
            return False

    snapshot_mgr = WorkspaceSnapshotManager(workspace_root=workspace_dir)
    runner = ToolDAGRunner(
        tool_registry=tool_registry,
        snapshot_manager=snapshot_mgr,
        planner=planner,
        enable_rollback_on_failure=True,
    )

    if not as_json:
        print(f"[NOVA RUNNER] Executing {len(plan.steps)} DAG steps (Interactive={interactive})...\n")

    result = await runner.execute(
        plan=plan,
        interactive_callback=interactive_confirm if interactive else None,
    )

    if as_json:
        print(json.dumps(result.model_dump(), indent=2, default=str))
    else:
        print("=" * 80)
        print(f" REACT PLAN EXECUTION REPORT: {result.plan_id}")
        print(f" Goal:             {result.goal}")
        print(f" Status:           {result.status.upper()}")
        print(f" Executed Steps:   {result.executed_steps} / {len(plan.steps)} (Failed: {result.failed_steps})")
        print(f" Duration:         {result.duration_ms:.2f} ms")
        recovery = "CLEAN" if result.status == "completed" else "NOT RESTORED"
        if result.rollback_occurred:
            recovery = "TRIGGERED & RESTORED"
        print(f" Rollback Status:  {recovery}")
        if result.audit_log_path:
            print(f" Audit Trail:      {result.audit_log_path}")
        print("-" * 80)
        print("FINAL SYNTHESIS / SUMMARY:")
        print(result.final_synthesis or "(No synthesis generated)")
        print("=" * 80 + "\n")

    return 0 if result.status == "completed" else 1
