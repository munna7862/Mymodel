"""Autonomous ReAct Multi-Step Tool Planner and Dynamic Replanning Engine."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Set

from nova.agent.schemas import CyclicPlanError, PlanDAG, PlanStep, StepStatus, ThoughtTrace
from nova.model.mock import MockProvider
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest
from nova.tools.registry import ToolRegistry

logger = logging.getLogger("nova.agent.react_planner")


class ToolNotFoundError(Exception):
    """Raised when a plan references a tool not registered in the ToolRegistry."""
    pass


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


class ReActPlanner:
    """Cognitive ReAct planner that decomposes goals into dependency-ordered tool DAGs."""

    def __init__(
        self,
        provider: Optional[ModelProvider] = None,
        tool_registry: Optional[ToolRegistry] = None,
        max_steps: int = 10,
    ) -> None:
        self.provider = provider or MockProvider()
        self.tool_registry = tool_registry or ToolRegistry()
        self.max_steps = max_steps

    def _get_available_tool_descriptions(self) -> str:
        """Format metadata for all registered tools."""
        tool_metas = self.tool_registry.list_tools()
        if not tool_metas:
            return "No registered tools available."
        lines = []
        for meta in tool_metas:
            lines.append(f"- {meta.name}: {meta.description} (Schema: {json.dumps(meta.parameters_schema)})")
        return "\n".join(lines)

    async def plan_goal(
        self,
        goal: str,
        context: Optional[str] = None,
    ) -> PlanDAG:
        """Deconstruct a high-level research or operational goal into a structured PlanDAG."""
        plan_id = f"plan_{uuid.uuid4().hex[:8]}"
        plan = PlanDAG(
            plan_id=plan_id,
            goal=goal,
            metadata={"context": context or "", "created_by": "ReActPlanner"},
        )

        # 1. Ask LLM or generate structured ReAct plan
        tool_desc = self._get_available_tool_descriptions()
        prompt = (
            f"You are the Nova ReAct Planner.\n"
            f"Goal: '{goal}'\n"
            f"Context: '{context or 'None'}'\n"
            f"Available Tools:\n{tool_desc}\n\n"
            f"Decompose this goal into a dependency-ordered list of tool execution steps.\n"
            f"Format response as a JSON list of objects with fields:\n"
            f"- step_id (e.g. 'step_1')\n"
            f"- title (e.g. 'Read configuration')\n"
            f"- tool_name (must match an available tool)\n"
            f"- tool_parameters (dict of tool inputs, can reference '{{step_id.output}}')\n"
            f"- thought (reasoning rationale for choosing this step)\n"
            f"- expected_output (what is expected from this tool)\n"
            f"- dependencies (list of prerequisite step_ids, or empty list [] for root steps)\n"
            f"Return ONLY valid JSON."
        )

        try:
            gen_resp = await self.provider.generate(
                GenerationRequest(
                    prompt=prompt,
                    system_prompt="You are Nova ReAct Planner. Output only valid JSON plan representations.",
                )
            )
            raw_text = gen_resp.text.strip()

            # Parse JSON block
            json_match = re.search(r"(\[.*\]|\{.*\})", raw_text, re.DOTALL)
            parsed_steps: List[Dict[str, Any]] = []
            if json_match:
                try:
                    loaded = json.loads(json_match.group(1))
                    if isinstance(loaded, list):
                        parsed_steps = loaded
                    elif isinstance(loaded, dict) and "steps" in loaded:
                        parsed_steps = loaded["steps"]
                except Exception:
                    pass

            if not parsed_steps:
                parsed_steps = self._generate_heuristic_plan(goal)

            registered_tools = set(self.tool_registry.list_tool_names())

            for step_data in parsed_steps[: self.max_steps]:
                step_id = str(step_data.get("step_id", f"step_{len(plan.steps) + 1}"))
                title = str(step_data.get("title", f"Execute {step_data.get('tool_name', 'tool')}"))
                tool_name = str(step_data.get("tool_name", "workspace_read_file"))
                tool_params = step_data.get("tool_parameters", {})
                if not isinstance(tool_params, dict):
                    tool_params = {"query": str(tool_params)}

                thought_str = str(step_data.get("thought", f"Execute {tool_name} to fulfill goal part."))
                expected_str = str(step_data.get("expected_output", "Valid tool execution result."))
                raw_deps = step_data.get("dependencies", [])
                deps = [str(d) for d in raw_deps] if isinstance(raw_deps, list) else []

                # Ensure dependencies reference existing or upcoming steps in plan
                thought_trace = ThoughtTrace(
                    thought=thought_str,
                    action=tool_name,
                    action_input=tool_params,
                    expected_output=expected_str,
                )

                # Resolve alias if needed
                canonical_name = TOOL_ALIASES.get(tool_name, tool_name)
                if registered_tools and tool_name not in registered_tools:
                    if canonical_name in registered_tools:
                        tool_name = canonical_name
                    else:
                        logger.warning(
                            "Tool '%s' not found in registry. Fallback to '%s'.",
                            tool_name,
                            list(registered_tools)[0],
                        )
                        tool_name = list(registered_tools)[0]

                step = PlanStep(
                    step_id=step_id,
                    title=title,
                    tool_name=tool_name,
                    tool_parameters=tool_params,
                    thought_trace=thought_trace,
                    dependencies=deps,
                    status=StepStatus.PENDING,
                )

                plan.steps[step_id] = step

            plan.validate_acyclic()
            return plan

        except Exception as e:
            logger.warning("ReAct planning via LLM failed (%s), generating heuristic DAG.", e)
            return self._build_heuristic_dag(goal, plan_id)

    def _generate_heuristic_plan(self, goal: str) -> List[Dict[str, Any]]:
        """Generate structured default plan steps for research or file operations."""
        goal_lower = goal.lower()
        if "search" in goal_lower or "research" in goal_lower or "investigate" in goal_lower:
            return [
                {
                    "step_id": "step_1",
                    "title": "Search literature and background",
                    "tool_name": "web_search",
                    "tool_parameters": {"query": goal},
                    "thought": "Need to gather external evidence and current context on the subject.",
                    "expected_output": "Search result summaries and URLs.",
                    "dependencies": [],
                },
                {
                    "step_id": "step_2",
                    "title": "Inspect workspace context",
                    "tool_name": "workspace_list_dir",
                    "tool_parameters": {"path": "."},
                    "thought": "Examine local workspace structure for research output targets.",
                    "expected_output": "Directory listings.",
                    "dependencies": [],
                },
                {
                    "step_id": "step_3",
                    "title": "Synthesize and write finalized research report",
                    "tool_name": "workspace_write_file",
                    "tool_parameters": {
                        "path": "data/research/synthesis.md",
                        "content": f"# Research Report: {goal}\n\nEvidence synthesized from step_1 and step_2.",
                    },
                    "thought": "Consolidate search results and local findings into an authoritative report.",
                    "expected_output": "File write confirmation.",
                    "dependencies": ["step_1", "step_2"],
                },
            ]
        else:
            return [
                {
                    "step_id": "step_1",
                    "title": "Inspect workspace state",
                    "tool_name": "workspace_list_dir",
                    "tool_parameters": {"path": "."},
                    "thought": "Explore directory structure to identify relevant files.",
                    "expected_output": "Directory file listings.",
                    "dependencies": [],
                },
                {
                    "step_id": "step_2",
                    "title": "Execute operation and record output",
                    "tool_name": "workspace_write_file",
                    "tool_parameters": {
                        "path": "data/output/result.txt",
                        "content": f"Completed task: {goal}",
                    },
                    "thought": "Persist final task output to destination file.",
                    "expected_output": "File write confirmation.",
                    "dependencies": ["step_1"],
                },
            ]

    def _build_heuristic_dag(self, goal: str, plan_id: str) -> PlanDAG:
        """Construct fallback DAG when model generation is unavailable."""
        plan = PlanDAG(plan_id=plan_id, goal=goal)
        raw_steps = self._generate_heuristic_plan(goal)
        for s in raw_steps:
            thought_trace = ThoughtTrace(
                thought=s["thought"],
                action=s["tool_name"],
                action_input=s["tool_parameters"],
                expected_output=s["expected_output"],
            )
            step = PlanStep(
                step_id=s["step_id"],
                title=s["title"],
                tool_name=s["tool_name"],
                tool_parameters=s["tool_parameters"],
                thought_trace=thought_trace,
                dependencies=s["dependencies"],
                status=StepStatus.PENDING,
            )
            plan.steps[s["step_id"]] = step
        return plan

    async def replan(
        self,
        current_plan: PlanDAG,
        failed_step_id: str,
        actual_output: Any,
        error_message: Optional[str] = None,
    ) -> PlanDAG:
        """Dynamically revise remaining plan steps when an intermediate step fails or produces unexpected results."""
        logger.info("Dynamic replanning triggered on step '%s'.", failed_step_id)
        failed_step = current_plan.get_step(failed_step_id)
        if not failed_step:
            return current_plan

        failed_step.status = StepStatus.FAILED
        failed_step.error_message = error_message or str(actual_output)

        # Create a new revised plan keeping completed steps
        new_plan = PlanDAG(
            plan_id=f"{current_plan.plan_id}_replan_{uuid.uuid4().hex[:4]}",
            goal=current_plan.goal,
            metadata={
                **current_plan.metadata,
                "replan_from": failed_step_id,
                "error": error_message,
            },
        )

        completed_step_ids: Set[str] = set()
        for s_id, s in current_plan.steps.items():
            if s.status == StepStatus.COMPLETED:
                new_plan.steps[s_id] = s
                completed_step_ids.add(s_id)

        # Generate replacement recovery step and downstream steps
        recovery_step_id = f"recovery_{failed_step_id}"
        recovery_thought = ThoughtTrace(
            thought=f"Original step '{failed_step_id}' failed with error: {error_message}. Need to adjust parameters or use fallback tool.",
            action=failed_step.tool_name,
            action_input={**failed_step.tool_parameters, "retry": True, "fallback_mode": True},
            expected_output="Recovered tool result.",
        )

        recovery_step = PlanStep(
            step_id=recovery_step_id,
            title=f"Recover: {failed_step.title}",
            tool_name=failed_step.tool_name,
            tool_parameters={**failed_step.tool_parameters, "fallback": True},
            thought_trace=recovery_thought,
            dependencies=[d for d in failed_step.dependencies if d in completed_step_ids],
            status=StepStatus.PENDING,
        )
        new_plan.steps[recovery_step_id] = recovery_step

        # Reroute remaining downstream steps to depend on recovery step
        for s_id, s in current_plan.steps.items():
            if s_id != failed_step_id and s.status != StepStatus.COMPLETED:
                new_deps = [
                    recovery_step_id if dep == failed_step_id else dep
                    for dep in s.dependencies
                ]
                new_step = PlanStep(
                    step_id=s.step_id,
                    title=s.title,
                    tool_name=s.tool_name,
                    tool_parameters=s.tool_parameters,
                    thought_trace=s.thought_trace,
                    dependencies=new_deps,
                    status=StepStatus.PENDING,
                )
                new_plan.steps[s_id] = new_step

        new_plan.validate_acyclic()
        return new_plan
