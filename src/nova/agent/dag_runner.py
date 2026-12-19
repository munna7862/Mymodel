"""Tool Execution DAG Runner with topological concurrency, data binding, and circuit breaker guards."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set

from nova.agent.circuit_breaker import (
    CircuitBreakerTriggeredError,
    LoopCircuitBreaker,
    StepExecutionError,
)
from nova.agent.react_planner import ReActPlanner
from nova.agent.schemas import PlanDAG, PlanStep, ReActPlanResult, StepStatus
from nova.agent.snapshot_manager import SecurityViolationError, WorkspaceSnapshotManager
from nova.tools.policy import ToolPolicyEngine
from nova.tools.registry import ToolRegistry

logger = logging.getLogger("nova.agent.dag_runner")


TOOL_ALIASES = {
    "filesystem_read": "workspace_read_file",
    "read_file": "workspace_read_file",
    "filesystem_write": "workspace_write_file",
    "write_file": "workspace_write_file",
    "filesystem_list": "workspace_list_dir",
    "list_dir": "workspace_list_dir",
    "shell_exec": "sandboxed_shell",
    "python_exec": "sandboxed_shell",
}

DEFAULT_GRANTED_CAPABILITIES: Set[str] = {
    "workspace.read",
    "workspace.write",
    "workspace.execute_python",
    "workspace.execute_tests",
    "network.search",
    "network.http",
}


class ToolDAGRunner:
    """Orchestrates concurrent and dependency-ordered execution of tool action DAGs."""

    def __init__(
        self,
        tool_registry: Optional[ToolRegistry] = None,
        circuit_breaker: Optional[LoopCircuitBreaker] = None,
        snapshot_manager: Optional[WorkspaceSnapshotManager] = None,
        planner: Optional[ReActPlanner] = None,
        granted_capabilities: Optional[Set[str]] = None,
        concurrency_limit: int = 4,
        enable_rollback_on_failure: bool = True,
        max_replans: int = 2,
    ) -> None:
        self.tool_registry = tool_registry or ToolRegistry()
        self.circuit_breaker = circuit_breaker or LoopCircuitBreaker()
        self.snapshot_manager = snapshot_manager
        self.planner = planner
        self.granted_capabilities = (
            granted_capabilities
            if granted_capabilities is not None
            else DEFAULT_GRANTED_CAPABILITIES
        )
        self.concurrency_limit = max(1, concurrency_limit)
        self.enable_rollback_on_failure = enable_rollback_on_failure
        self.max_replans = max_replans
        self._semaphore = asyncio.Semaphore(self.concurrency_limit)

    def _resolve_parameters(
        self,
        parameters: Dict[str, Any],
        completed_outputs: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Resolve templated variables (e.g. '{{step_1.output}}' or '{{step_1.output.key}}')."""
        resolved: Dict[str, Any] = {}

        for key, value in parameters.items():
            if isinstance(value, str):
                # Pattern: {{step_id.output}} or {{step_id.output.key}}
                match = re.fullmatch(r"\{\{([\w\-]+)\.output(?:\.([\w\-]+))?\}\}", value.strip())
                if match:
                    dep_step_id, subkey = match.group(1), match.group(2)
                    dep_out = completed_outputs.get(dep_step_id)
                    if subkey and isinstance(dep_out, dict):
                        resolved[key] = dep_out.get(subkey, "")
                    elif subkey == "content" and isinstance(dep_out, str):
                        resolved[key] = dep_out
                    else:
                        resolved[key] = dep_out if dep_out is not None else value
                else:
                    # In-string replacement
                    def _replace(m: re.Match[str]) -> str:
                        dep_step_id, subkey = m.group(1), m.group(2)
                        dep_out = completed_outputs.get(dep_step_id)
                        if subkey and isinstance(dep_out, dict):
                            return str(dep_out.get(subkey, ""))
                        elif subkey == "content" and isinstance(dep_out, str):
                            return str(dep_out)
                        return str(dep_out) if dep_out is not None else m.group(0)

                    resolved[key] = re.sub(
                        r"\{\{([\w\-]+)\.output(?:\.([\w\-]+))?\}\}",
                        _replace,
                        value,
                    )
            elif isinstance(value, dict):
                resolved[key] = self._resolve_parameters(value, completed_outputs)
            elif isinstance(value, list):
                resolved[key] = [
                    self._resolve_parameters({"item": v}, completed_outputs)["item"]
                    if isinstance(v, (str, dict, list))
                    else v
                    for v in value
                ]
            else:
                resolved[key] = value

        return resolved

    async def _execute_single_step(
        self,
        step: PlanStep,
        completed_outputs: Dict[str, Any],
        interactive_callback: Optional[Callable[[PlanStep], Awaitable[bool]]] = None,
    ) -> Any:
        """Execute a single PlanStep with parameter binding, policy check, and circuit breaker."""
        async with self._semaphore:
            step.status = StepStatus.READY

            # Interactive approval if requested
            if interactive_callback is not None:
                approved = await interactive_callback(step)
                if not approved:
                    step.status = StepStatus.SKIPPED
                    step.error_message = "Step rejected during interactive review."
                    raise StepExecutionError(f"Step '{step.step_id}' rejected by user.")

            step.status = StepStatus.RUNNING
            start_time = time.perf_counter()

            # 1. Resolve parameters
            resolved_params = self._resolve_parameters(step.tool_parameters, completed_outputs)

            # 2. Record invocation in circuit breaker
            self.circuit_breaker.record_invocation(step.tool_name, resolved_params)

            # 3. Resolve tool name (exact or alias)
            actual_tool_name = step.tool_name
            tool = self.tool_registry.get_tool(actual_tool_name)
            if not tool and actual_tool_name in TOOL_ALIASES:
                actual_tool_name = TOOL_ALIASES[actual_tool_name]
                tool = self.tool_registry.get_tool(actual_tool_name)

            if not tool:
                raise KeyError(f"Tool '{step.tool_name}' is not registered in ToolRegistry.")

            try:
                # Support execution via ToolRegistry policy check
                loop = asyncio.get_running_loop()
                result = await loop.run_in_executor(
                    None,
                    lambda: self.tool_registry.execute(
                        actual_tool_name,
                        resolved_params,
                        granted_capabilities=self.granted_capabilities,
                    ),
                )

                step.duration_ms = (time.perf_counter() - start_time) * 1000.0
                step.output = result
                step.status = StepStatus.COMPLETED
                self.circuit_breaker.record_success()
                return result

            except Exception as e:
                step.duration_ms = (time.perf_counter() - start_time) * 1000.0
                step.status = StepStatus.FAILED
                step.error_message = str(e)
                self.circuit_breaker.record_failure(str(e))
                raise

    async def execute(
        self,
        plan: PlanDAG,
        interactive_callback: Optional[Callable[[PlanStep], Awaitable[bool]]] = None,
    ) -> ReActPlanResult:
        """Execute complete PlanDAG with topological concurrency, dynamic replanning, and rollback."""
        start_time = time.perf_counter()
        plan.validate_acyclic()

        active_plan = copy.deepcopy(plan)
        snapshot_id: Optional[str] = None
        rollback_occurred = False
        replan_count = 0

        completed_outputs: Dict[str, Any] = {}
        executed_steps = 0
        failed_steps = 0

        try:
            if self.snapshot_manager is not None:
                snapshot_id = self.snapshot_manager.capture_snapshot()
            while True:
                # Compute layers for remaining uncompleted steps
                layers = active_plan.topological_sort()
                # Find the next executable layer (steps whose dependencies are all COMPLETED)
                pending_layer: Optional[List[str]] = None
                for layer in layers:
                    uncompleted = [
                        s_id
                        for s_id in layer
                        if active_plan.steps[s_id].status not in (StepStatus.COMPLETED, StepStatus.SKIPPED)
                    ]
                    if uncompleted:
                        pending_layer = uncompleted
                        break

                if not pending_layer:
                    # All steps completed!
                    break

                # Execute ready steps in parallel
                tasks = [
                    self._execute_single_step(
                        active_plan.steps[step_id],
                        completed_outputs,
                        interactive_callback,
                    )
                    for step_id in pending_layer
                ]

                results = await asyncio.gather(*tasks, return_exceptions=True)

                step_failed = False
                failed_step_id = ""
                failure_exception: Optional[Exception] = None

                for s_id, res in zip(pending_layer, results):
                    if isinstance(res, Exception):
                        step_failed = True
                        failed_step_id = s_id
                        failure_exception = res
                        failed_steps += 1
                    else:
                        executed_steps += 1
                        completed_outputs[s_id] = res

                if step_failed:
                    logger.warning(
                        "Step '%s' failed with error: %s",
                        failed_step_id,
                        failure_exception,
                    )

                    # Dynamic replanning attempt if planner available
                    if (
                        self.planner is not None
                        and replan_count < self.max_replans
                        and not isinstance(failure_exception, CircuitBreakerTriggeredError)
                    ):
                        replan_count += 1
                        logger.info("Attempting dynamic replan (attempt %d/%d)...", replan_count, self.max_replans)
                        active_plan = await self.planner.replan(
                            current_plan=active_plan,
                            failed_step_id=failed_step_id,
                            actual_output=str(failure_exception),
                            error_message=str(failure_exception),
                        )
                        continue
                    else:
                        # Unrecoverable step failure
                        raise failure_exception or StepExecutionError(f"Step '{failed_step_id}' failed.")

            # Plan successfully completed
            duration_ms = (time.perf_counter() - start_time) * 1000.0

            # Synthesize final output
            final_synthesis = (
                f"Successfully completed {executed_steps} tool steps for goal: '{plan.goal}'.\n"
                f"Outputs:\n"
                + "\n".join(f"- [{k}]: {str(v)[:150]}" for k, v in completed_outputs.items())
            )

            # Audit logging
            diffs = self.snapshot_manager.get_diffs(snapshot_id) if (self.snapshot_manager and snapshot_id) else {}
            if self.snapshot_manager:
                self.snapshot_manager.log_audit_entry(
                    goal=plan.goal,
                    plan_id=plan.plan_id,
                    status="completed",
                    diffs=diffs,
                    details={"executed_steps": executed_steps, "duration_ms": duration_ms},
                )

            return ReActPlanResult(
                plan_id=plan.plan_id,
                goal=plan.goal,
                status="completed",
                executed_steps=executed_steps,
                failed_steps=failed_steps,
                duration_ms=duration_ms,
                final_synthesis=final_synthesis,
                snapshots_taken=1 if snapshot_id else 0,
                rollback_occurred=False,
                audit_log_path=str(self.snapshot_manager.audit_log_path) if self.snapshot_manager else None,
                step_outputs=completed_outputs,
            )

        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            logger.error("DAG execution failed: %s", e)

            recovery_error = ""
            if self.snapshot_manager is not None and snapshot_id is None:
                recovery_error = " Snapshot unavailable. No tools were run."
            failed_paths: list[str] = []
            diffs_before_rollback = {}
            if self.snapshot_manager is not None and snapshot_id is not None:
                try:
                    diffs_before_rollback = self.snapshot_manager.get_diffs(snapshot_id)
                    if self.enable_rollback_on_failure:
                        report = self.snapshot_manager.rollback(snapshot_id)
                        rollback_occurred = report["status"] == "rolled_back"
                        if not rollback_occurred:
                            failed_paths = report["failed"]
                            recovery_error = " Rollback incomplete. Check the audit log."
                except (OSError, SecurityViolationError):
                    logger.exception("Unable to safely compare or restore the workspace")
                    recovery_error = " Workspace recovery failed. Check the audit log."

                self.snapshot_manager.log_audit_entry(
                    goal=plan.goal,
                    plan_id=plan.plan_id,
                    status="failed_rolled_back" if rollback_occurred else "failed",
                    diffs=diffs_before_rollback,
                    error=str(e) + recovery_error,
                    details={
                        "executed_steps": executed_steps, "failed_steps": failed_steps,
                        "unrestored_files": failed_paths,
                    },
                )

            return ReActPlanResult(
                plan_id=plan.plan_id,
                goal=plan.goal,
                status="rolled_back" if rollback_occurred else "failed",
                executed_steps=executed_steps,
                failed_steps=failed_steps,
                duration_ms=duration_ms,
                final_synthesis=f"Execution failed: {e}{recovery_error}",
                snapshots_taken=1 if snapshot_id else 0,
                rollback_occurred=rollback_occurred,
                audit_log_path=str(self.snapshot_manager.audit_log_path) if self.snapshot_manager else None,
                step_outputs=completed_outputs,
            )
