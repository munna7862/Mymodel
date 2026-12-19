"""Unit tests for Autonomous ResearchMissionRunner."""

import pytest
from pathlib import Path

from nova.model.mock import MockProvider
from nova.orchestrator.events import EventBus, EventType
from nova.orchestrator.mission import (
    MissionPlan,
    MissionResult,
    MissionStatus,
    ResearchMissionRunner,
)
from nova.tools.policy import ToolCapability, ToolPolicyEngine
from nova.tools.registry import ToolRegistry
from nova.training.candidate_collector import CandidateCollector


@pytest.mark.asyncio
async def test_mission_runner_planning() -> None:
    runner = ResearchMissionRunner()
    plan = await runner.plan_mission("Investigate exoplanet atmospheres")

    assert isinstance(plan, MissionPlan)
    assert plan.goal == "Investigate exoplanet atmospheres"
    assert len(plan.steps) >= 3
    assert plan.status == MissionStatus.PLANNING
    assert plan.steps[0].title == "Literature & Background Gathering"


@pytest.mark.asyncio
async def test_mission_runner_execution_success() -> None:
    provider = MockProvider(default_response="Synthesized research report on exoplanet atmospheres.")
    bus = EventBus()
    collector = CandidateCollector()

    runner = ResearchMissionRunner(
        provider=provider,
        event_bus=bus,
        candidate_collector=collector,
    )

    result = await runner.execute_mission(
        goal="Investigate exoplanet atmospheres",
        max_steps=2,
    )

    assert isinstance(result, MissionResult)
    assert result.status == MissionStatus.COMPLETED
    assert result.steps_completed == 2
    assert "Synthesized research report" in result.synthesis_report
    assert result.confidence_score == 0.0  # No verified evidence
    assert result.training_samples_created == 0

    events = bus.get_recent_events(event_type=EventType.MISSION_PROGRESS)
    assert len(events) >= 2


@pytest.mark.asyncio
async def test_mission_runner_handles_provider_error() -> None:
    provider = MockProvider(error_to_raise=RuntimeError("Model inference timeout"))
    runner = ResearchMissionRunner(provider=provider)
    result = await runner.execute_mission(goal="Failing goal", max_steps=2)

    assert result.status == MissionStatus.FAILED
    assert "unexpected error" in result.synthesis_report
