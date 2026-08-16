"""Schemas for Agent context, messages, responses, and ReAct DAG planning."""

from __future__ import annotations

import time
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Set
from pydantic import BaseModel, Field, field_validator

from nova.model.schemas import TimingMetrics, TokenUsage


class ChatMessage(BaseModel):
    """A single turn in a conversational history."""

    role: Literal["system", "user", "assistant"] = Field(
        ...,
        description="Role of the message sender.",
    )
    content: str = Field(..., min_length=1, description="Message text content.")
    timestamp: float = Field(
        default_factory=time.time,
        description="Unix epoch timestamp when the message was recorded.",
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Optional metadata associated with the message turn.",
    )

    @field_validator("content")
    @classmethod
    def validate_content_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Message content cannot be whitespace only.")
        return v


class AgentResponse(BaseModel):
    """Structured response from the NovaAgent generation pipeline."""

    text: str = Field(..., description="Generated assistant response text.")
    model_name: str = Field(..., description="Underlying model that produced the output.")
    usage: TokenUsage = Field(default_factory=TokenUsage, description="Token consumption metrics.")
    timing: TimingMetrics = Field(default_factory=TimingMetrics, description="Execution and latency metrics.")
    finish_reason: Optional[str] = Field(default="stop", description="Generation completion reason.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Pipeline response metadata.")


class StepStatus(str, Enum):
    """Status lifecycle of an individual execution step in a DAG."""

    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ROLLED_BACK = "rolled_back"


class ThoughtTrace(BaseModel):
    """Structured ReAct reasoning trace produced prior to tool invocation."""

    thought: str = Field(..., description="Logical reasoning rationale behind selecting this step.")
    action: str = Field(..., description="Target tool or action name to invoke.")
    action_input: Dict[str, Any] = Field(
        default_factory=dict,
        description="Parameters and arguments passed to the tool.",
    )
    expected_output: str = Field(
        default="",
        description="Anticipated structure or hypothesis of the output.",
    )
    timestamp: float = Field(
        default_factory=time.time,
        description="Unix epoch timestamp when the thought was recorded.",
    )


class PlanStep(BaseModel):
    """Individual execution step node within a task Directed Acyclic Graph (DAG)."""

    step_id: str = Field(..., description="Unique identifier for the step (e.g. 'step_1').")
    title: str = Field(..., description="Short descriptive title of the step.")
    tool_name: str = Field(..., description="Name of registered tool to execute.")
    tool_parameters: Dict[str, Any] = Field(
        default_factory=dict,
        description="Arguments passed to the tool, supporting variable templating (e.g. '{{step_1.output}}').",
    )
    thought_trace: Optional[ThoughtTrace] = Field(
        default=None,
        description="ReAct reasoning trace associated with this step.",
    )
    dependencies: List[str] = Field(
        default_factory=list,
        description="List of prerequisite step IDs that must complete before this step can run.",
    )
    status: StepStatus = Field(
        default=StepStatus.PENDING,
        description="Current execution lifecycle status.",
    )
    output: Optional[Any] = Field(
        default=None,
        description="Execution output result returned by the tool.",
    )
    error_message: Optional[str] = Field(
        default=None,
        description="Error description if step execution failed.",
    )
    duration_ms: float = Field(
        default=0.0,
        description="Execution duration in milliseconds.",
    )
    is_critical: bool = Field(
        default=True,
        description="If True, failure of this step fails the DAG unless replanned.",
    )


class CyclicPlanError(Exception):
    """Raised when a PlanDAG contains cyclical dependencies."""
    pass


class PlanDAG(BaseModel):
    """Dependency-ordered Directed Acyclic Graph (DAG) of sandboxed tool execution steps."""

    plan_id: str = Field(..., description="Unique plan identifier.")
    goal: str = Field(..., description="High-level goal or research objective being solved.")
    steps: Dict[str, PlanStep] = Field(
        default_factory=dict,
        description="Dictionary mapping step_id to PlanStep instance.",
    )
    created_at: float = Field(
        default_factory=time.time,
        description="Unix epoch timestamp when the plan was constructed.",
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Arbitrary plan metadata and execution context.",
    )

    def add_step(self, step: PlanStep) -> None:
        """Add a step to the DAG and validate acyclicity."""
        self.steps[step.step_id] = step
        self.validate_acyclic()

    def get_step(self, step_id: str) -> Optional[PlanStep]:
        """Retrieve a step by ID."""
        return self.steps.get(step_id)

    def get_root_steps(self) -> List[PlanStep]:
        """Get all steps with no unsatisfied dependencies."""
        return [step for step in self.steps.values() if not step.dependencies]

    def get_downstream_steps(self, step_id: str) -> List[PlanStep]:
        """Get all steps that directly depend on step_id."""
        return [step for step in self.steps.values() if step_id in step.dependencies]

    def get_upstream_steps(self, step_id: str) -> List[PlanStep]:
        """Get all direct prerequisite steps for step_id."""
        step = self.get_step(step_id)
        if not step:
            return []
        return [self.steps[dep_id] for dep_id in step.dependencies if dep_id in self.steps]

    def validate_acyclic(self) -> bool:
        """Validate that the graph contains no cycles using Kahn's algorithm or DFS.
        
        Raises:
            CyclicPlanError: If a cycle is detected.
        """
        in_degree: Dict[str, int] = {k: 0 for k in self.steps}
        for step in self.steps.values():
            for dep in step.dependencies:
                if dep in in_degree:
                    in_degree[step.step_id] = in_degree.get(step.step_id, 0)

        # Count in-degrees (dependencies)
        for step_id, step in self.steps.items():
            in_degree[step_id] = len([dep for dep in step.dependencies if dep in self.steps])

        queue = [step_id for step_id, degree in in_degree.items() if degree == 0]
        visited_count = 0

        while queue:
            node = queue.pop(0)
            visited_count += 1
            for downstream in self.get_downstream_steps(node):
                in_degree[downstream.step_id] -= 1
                if in_degree[downstream.step_id] == 0:
                    queue.append(downstream.step_id)

        if visited_count < len(self.steps):
            raise CyclicPlanError(
                f"Cyclic dependency detected in PlanDAG '{self.plan_id}'. "
                f"Processed {visited_count}/{len(self.steps)} nodes."
            )
        return True

    def topological_sort(self) -> List[List[str]]:
        """Return execution layers where all steps in a layer can be executed in parallel.
        
        Returns:
            List of lists of step_ids, ordered from initial roots to final sinks.
        """
        self.validate_acyclic()
        in_degree: Dict[str, int] = {
            step_id: len([dep for dep in step.dependencies if dep in self.steps])
            for step_id, step in self.steps.items()
        }
        layers: List[List[str]] = []
        visited: Set[str] = set()

        while len(visited) < len(self.steps):
            current_layer = [
                step_id
                for step_id, degree in in_degree.items()
                if degree == 0 and step_id not in visited
            ]
            if not current_layer:
                break
            layers.append(current_layer)
            for node in current_layer:
                visited.add(node)
                for downstream in self.get_downstream_steps(node):
                    in_degree[downstream.step_id] -= 1

        return layers

    def render_ascii(self) -> str:
        """Render a readable ASCII visualization of the DAG dependency tree."""
        if not self.steps:
            return "(Empty PlanDAG)"

        layers = self.topological_sort()
        lines: List[str] = [
            f"=== PlanDAG: {self.plan_id} (Goal: '{self.goal}') ===",
            f"Total Steps: {len(self.steps)} | Execution Layers: {len(layers)}",
            "-" * 60,
        ]

        for layer_idx, layer in enumerate(layers, 1):
            lines.append(f"Layer {layer_idx} (Parallel Batch):")
            for step_id in layer:
                step = self.steps[step_id]
                status_symbol = {
                    StepStatus.PENDING: "[ ]",
                    StepStatus.READY: "[*]",
                    StepStatus.RUNNING: "[~]",
                    StepStatus.COMPLETED: "[x]",
                    StepStatus.FAILED: "[!]",
                    StepStatus.SKIPPED: "[-]",
                    StepStatus.ROLLED_BACK: "[R]",
                }.get(step.status, "[?]")

                dep_str = f" <- deps: ({', '.join(step.dependencies)})" if step.dependencies else " (Root)"
                lines.append(f"  {status_symbol} {step.step_id}: {step.title} [{step.tool_name}]{dep_str}")
                if step.thought_trace and step.thought_trace.thought:
                    lines.append(f"      Thought: {step.thought_trace.thought}")

        lines.append("-" * 60)
        return "\n".join(lines)


class ReActPlanResult(BaseModel):
    """Final execution summary of a ReAct DAG plan run."""

    plan_id: str = Field(..., description="Executed plan ID.")
    goal: str = Field(..., description="Original goal.")
    status: str = Field(..., description="Final plan status (completed, failed, rolled_back).")
    executed_steps: int = Field(default=0, description="Total steps executed.")
    failed_steps: int = Field(default=0, description="Total steps failed.")
    duration_ms: float = Field(default=0.0, description="Total execution duration in milliseconds.")
    final_synthesis: Optional[str] = Field(default=None, description="Synthesized final report/answer.")
    snapshots_taken: int = Field(default=0, description="Number of filesystem snapshots taken.")
    rollback_occurred: bool = Field(default=False, description="Whether atomic rollback was performed.")
    audit_log_path: Optional[str] = Field(default=None, description="Path to security audit log.")
    step_outputs: Dict[str, Any] = Field(
        default_factory=dict,
        description="Mapping from step_id to tool output result.",
    )
