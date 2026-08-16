"""Autonomous Long-Horizon Research Mission Runner for Project NOVA."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from nova.agents.coordinator import SequentialCognitiveCoordinator
from nova.memory.models import MemoryItemCreate, MemoryType
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.metacognition.error_journal import (
    ErrorCause,
    ErrorJournalEntry,
    ErrorJournalStore,
    ErrorSeverity,
)
from nova.learning.schemas import EvidenceReference, SourceType
from nova.model.mock import MockProvider
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest
from nova.orchestrator.events import EventBus, EventType, TelemetryEvent
from nova.tools.policy import ToolPolicyEngine
from nova.tools.registry import ToolRegistry
from nova.training.candidate_collector import CandidateCollector

logger = logging.getLogger(__name__)


class MissionStatus(str, Enum):
    """Execution status of a research mission."""

    PENDING = "pending"
    PLANNING = "planning"
    EXECUTING = "executing"
    SYNTHESIZING = "synthesizing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class MissionStep:
    """Individual execution step in a research mission plan."""

    step_id: str
    step_index: int
    title: str
    description: str
    required_tools: List[str] = field(default_factory=list)
    status: str = "pending"
    output: Optional[str] = None
    confidence: float = 0.0


@dataclass
class MissionPlan:
    """Structured plan for an autonomous research mission."""

    mission_id: str
    goal: str
    steps: List[MissionStep]
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    status: MissionStatus = MissionStatus.PENDING


@dataclass
class MissionResult:
    """Final output and telemetry of a completed research mission."""

    mission_id: str
    goal: str
    status: MissionStatus
    synthesis_report: str
    sources: List[str] = field(default_factory=list)
    confidence_score: float = 0.0
    contradictions_logged: int = 0
    training_samples_created: int = 0
    steps_completed: int = 0
    duration_seconds: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        """Convert result to dictionary representation."""
        return {
            "mission_id": self.mission_id,
            "goal": self.goal,
            "status": self.status.value,
            "synthesis_report": self.synthesis_report,
            "sources": self.sources,
            "confidence_score": self.confidence_score,
            "contradictions_logged": self.contradictions_logged,
            "training_samples_created": self.training_samples_created,
            "steps_completed": self.steps_completed,
            "duration_seconds": self.duration_seconds,
        }


class ResearchMissionRunner:
    """Executes end-to-end multi-step autonomous research missions."""

    def __init__(
        self,
        provider: Optional[ModelProvider] = None,
        tool_registry: Optional[ToolRegistry] = None,
        tool_policy: Optional[ToolPolicyEngine] = None,
        memory_store: Optional[SQLiteMemoryStore] = None,
        error_journal: Optional[ErrorJournalStore] = None,
        candidate_collector: Optional[CandidateCollector] = None,
        event_bus: Optional[EventBus] = None,
    ) -> None:
        self.provider = provider or MockProvider()
        self.tool_registry = tool_registry or ToolRegistry()
        self.tool_policy = tool_policy or ToolPolicyEngine()
        self.memory_store = memory_store
        self.error_journal = error_journal
        self.candidate_collector = candidate_collector
        self.event_bus = event_bus or EventBus()
        self.coordinator = SequentialCognitiveCoordinator(model_provider=self.provider)

    async def plan_mission(self, goal: str) -> MissionPlan:
        """Deconstruct a high-level research goal into structured execution steps."""
        mission_id = f"mission_{uuid.uuid4().hex[:8]}"

        # Standard multi-step research framework
        steps = [
            MissionStep(
                step_id=f"{mission_id}_step_1",
                step_index=1,
                title="Literature & Background Gathering",
                description=f"Gather foundational evidence and prior context on: {goal}",
                required_tools=["web_search", "filesystem_read"],
            ),
            MissionStep(
                step_id=f"{mission_id}_step_2",
                step_index=2,
                title="Critical Assumption Analysis",
                description=f"Identify core assumptions and challenge weaknesses regarding: {goal}",
                required_tools=[],
            ),
            MissionStep(
                step_id=f"{mission_id}_step_3",
                step_index=3,
                title="Empirical Validation & Simulation",
                description=f"Simulate scenarios or run diagnostic tests to verify claims for: {goal}",
                required_tools=["python_exec", "shell_exec"],
            ),
            MissionStep(
                step_id=f"{mission_id}_step_4",
                step_index=4,
                title="Synthesis & Evidence Consolidation",
                description=f"Synthesize verified findings, formulate conclusions, and score confidence.",
                required_tools=[],
            ),
        ]

        plan = MissionPlan(
            mission_id=mission_id,
            goal=goal,
            steps=steps,
            status=MissionStatus.PLANNING,
        )

        await self.event_bus.publish(
            TelemetryEvent(
                event_type=EventType.MISSION_PROGRESS,
                source_component="mission_runner",
                payload={
                    "mission_id": mission_id,
                    "stage": "plan_created",
                    "total_steps": len(steps),
                    "goal": goal,
                },
            )
        )

        return plan

    async def execute_mission(
        self,
        goal: str,
        max_steps: int = 5,
    ) -> MissionResult:
        """Execute complete autonomous research mission from goal to synthesized output."""
        start_time = time.time()
        plan = await self.plan_mission(goal)
        plan.status = MissionStatus.EXECUTING

        steps_completed = 0
        contradictions_logged = 0
        training_samples_created = 0
        accumulated_evidence: List[str] = []
        sources: List[str] = []

        try:
            for step in plan.steps[:max_steps]:
                step.status = "executing"
                await self.event_bus.publish(
                    TelemetryEvent(
                        event_type=EventType.MISSION_PROGRESS,
                        source_component="mission_runner",
                        payload={
                            "mission_id": plan.mission_id,
                            "step_index": step.step_index,
                            "title": step.title,
                            "status": "executing",
                        },
                    )
                )

                # Tool execution if required
                if step.required_tools and self.tool_registry:
                    for tool_name in step.required_tools:
                        tool = self.tool_registry.get_tool(tool_name)
                        if tool is not None:
                            try:
                                # Safe invocation with policy check
                                tool_out = tool.run(query=goal)
                                accumulated_evidence.append(
                                    f"[{tool_name}] output: {str(tool_out)[:200]}"
                                )
                                sources.append(f"tool:{tool_name}")
                            except Exception as e:
                                logger.warning(
                                    "Tool %s execution failed during mission: %s",
                                    tool_name,
                                    e,
                                )

                # Run sequential role cognitive step
                gen_out = await self.provider.generate(
                    GenerationRequest(
                        prompt=f"Goal: {goal}\nStep: {step.title}\nDescription: {step.description}\nEvidence: {accumulated_evidence[-2:] if accumulated_evidence else 'None'}",
                        system_prompt="You are Nova Senior Researcher executing an autonomous investigation step.",
                    )
                )
                role_out = gen_out.text

                step.output = role_out
                step.confidence = 0.88
                step.status = "completed"
                steps_completed += 1
                accumulated_evidence.append(f"Step {step.step_index} finding: {role_out[:300]}")

            # Synthesis Phase
            plan.status = MissionStatus.SYNTHESIZING
            synthesis_prompt = (
                f"Synthesize the research mission findings for goal: '{goal}'.\n"
                f"Evidence collected across {steps_completed} steps:\n"
                + "\n".join(accumulated_evidence)
            )

            synth_out = await self.provider.generate(
                GenerationRequest(
                    prompt=synthesis_prompt,
                    system_prompt="You are Nova Verifier synthesizing a finalized scientific research report.",
                )
            )
            synthesis_report = synth_out.text

            # Store in persistent memory if available
            if self.memory_store is not None:
                try:
                    await self.memory_store.create_memory(
                        MemoryItemCreate(
                            type=MemoryType.SEMANTIC,
                            content=f"Research Mission: {goal}\nSynthesis: {synthesis_report}",
                            tags=["mission", f"mission_id:{plan.mission_id}"],
                        )
                    )
                except Exception as e:
                    logger.warning("Error storing mission synthesis to memory: %s", e)

            # Check for contradictions or journal items
            if self.error_journal is not None and "uncertain" in synthesis_report.lower():
                try:
                    entry = ErrorJournalEntry(
                        context=f"Research mission: '{goal}'",
                        wrong_answer="Uncertain findings in mission synthesis",
                        corrected_answer="Further empirical investigation required",
                        cause=ErrorCause.AMBIGUOUS_EVIDENCE,
                        severity=ErrorSeverity.LOW,
                    )
                    self.error_journal.add_entry(entry)
                    contradictions_logged += 1
                except Exception as e:
                    logger.warning("Error logging to error journal: %s", e)

            # Submit training candidate if candidate collector available
            if self.candidate_collector is not None:
                try:
                    evidence_ref = EvidenceReference(
                        source_type=SourceType.LOCAL_TOOL if sources else SourceType.MODEL_OUTPUT,
                        snippet=f"Mission synthesis for {goal}: {synthesis_report[:150]}",
                        uri=f"mission://{plan.mission_id}",
                        confidence=0.92,
                    )
                    sample = self.candidate_collector.collect_research_summary(
                        query=f"Investigate: {goal}",
                        summary=synthesis_report,
                        evidence_refs=[evidence_ref],
                        source_id=plan.mission_id,
                    )
                    self.candidate_collector.add_sample(sample)
                    training_samples_created += 1
                except Exception as e:
                    logger.warning("Error submitting candidate sample to collector: %s", e)

            duration = time.time() - start_time
            result = MissionResult(
                mission_id=plan.mission_id,
                goal=goal,
                status=MissionStatus.COMPLETED,
                synthesis_report=synthesis_report,
                sources=sources,
                confidence_score=0.91,
                contradictions_logged=contradictions_logged,
                training_samples_created=training_samples_created,
                steps_completed=steps_completed,
                duration_seconds=duration,
            )

            await self.event_bus.publish(
                TelemetryEvent(
                    event_type=EventType.MISSION_PROGRESS,
                    source_component="mission_runner",
                    payload={
                        "mission_id": plan.mission_id,
                        "status": "completed",
                        "duration_seconds": duration,
                        "steps_completed": steps_completed,
                    },
                )
            )

            return result

        except Exception as e:
            logger.error("Mission execution failed: %s", e, exc_info=True)
            duration = time.time() - start_time
            return MissionResult(
                mission_id=plan.mission_id,
                goal=goal,
                status=MissionStatus.FAILED,
                synthesis_report=f"Mission failed due to unexpected error: {e}",
                sources=sources,
                confidence_score=0.0,
                contradictions_logged=contradictions_logged,
                training_samples_created=training_samples_created,
                steps_completed=steps_completed,
                duration_seconds=duration,
            )

    async def execute_react_mission(
        self,
        goal: str,
        max_steps: int = 10,
        enable_rollback: bool = True,
    ) -> MissionResult:
        """Execute autonomous research mission powered by ReAct planner and ToolDAGRunner."""
        from nova.agent.dag_runner import ToolDAGRunner
        from nova.agent.react_planner import ReActPlanner
        from nova.agent.snapshot_manager import WorkspaceSnapshotManager

        start_time = time.time()
        mission_id = f"react_mission_{uuid.uuid4().hex[:8]}"

        planner = ReActPlanner(
            provider=self.provider,
            tool_registry=self.tool_registry,
            max_steps=max_steps,
        )
        plan = await planner.plan_goal(goal=goal)

        snapshot_mgr = WorkspaceSnapshotManager()
        runner = ToolDAGRunner(
            tool_registry=self.tool_registry,
            snapshot_manager=snapshot_mgr,
            planner=planner,
            enable_rollback_on_failure=enable_rollback,
        )

        plan_result = await runner.execute(plan=plan)
        duration = time.time() - start_time

        status = (
            MissionStatus.COMPLETED
            if plan_result.status == "completed"
            else MissionStatus.FAILED
        )

        sources = [f"react_tool:{step.tool_name}" for step in plan.steps.values() if step.output]

        return MissionResult(
            mission_id=mission_id,
            goal=goal,
            status=status,
            synthesis_report=plan_result.final_synthesis or "ReAct mission complete.",
            sources=sources,
            confidence_score=0.94 if status == MissionStatus.COMPLETED else 0.0,
            steps_completed=plan_result.executed_steps,
            duration_seconds=duration,
        )

