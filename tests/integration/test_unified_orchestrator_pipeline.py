"""Integration test for end-to-end Unified Orchestrator and Research Mission Pipeline."""

import pytest
from pathlib import Path
from typing import Any, Dict, List

from nova.identity.manager import IdentityManager
from nova.metacognition.error_journal import ErrorJournalStore
from nova.model.mock import MockProvider
from nova.orchestrator.events import EventBus, EventType, TelemetryEvent
from nova.orchestrator.mission import MissionResult, MissionStatus, ResearchMissionRunner
from nova.orchestrator.runner import NovaOrchestrator
from nova.tools.filesystem import ReadFileTool, WriteFileTool
from nova.tools.policy import ToolCapability, ToolPolicyEngine
from nova.tools.registry import ToolRegistry
from nova.training.candidate_collector import CandidateCollector


@pytest.mark.asyncio
async def test_end_to_end_research_mission_pipeline(tmp_path: Path) -> None:
    # 1. Setup workspace & sandboxed tools
    workspace = tmp_path / "sandbox"
    workspace.mkdir()
    read_tool = ReadFileTool(workspace_root=workspace)
    write_tool = WriteFileTool(workspace_root=workspace)

    policy = ToolPolicyEngine(
        default_granted_capabilities={
            ToolCapability.WORKSPACE_READ.value,
            ToolCapability.WORKSPACE_WRITE.value,
        }
    )
    registry = ToolRegistry()
    registry.register(read_tool)
    registry.register(write_tool)

    # 2. Setup cognitive infrastructure
    event_bus = EventBus()
    collector = CandidateCollector()
    journal_file = tmp_path / "error_journal.jsonl"
    journal = ErrorJournalStore(storage_path=journal_file)

    events_captured: List[TelemetryEvent] = []

    async def log_event(ev: TelemetryEvent) -> None:
        events_captured.append(ev)

    event_bus.subscribe(log_event)

    provider = MockProvider(default_response="Verified quantum computing benchmark synthesis.")

    # 3. Initialize Mission Runner
    runner = ResearchMissionRunner(
        provider=provider,
        tool_registry=registry,
        tool_policy=policy,
        error_journal=journal,
        candidate_collector=collector,
        event_bus=event_bus,
    )

    # 4. Execute full mission
    result: MissionResult = await runner.execute_mission(
        goal="Assess fault-tolerant quantum error correction",
        max_steps=3,
    )

    assert result.status == MissionStatus.COMPLETED
    assert result.steps_completed == 3
    assert result.confidence_score > 0.8
    assert "quantum" in result.synthesis_report.lower()
    assert result.training_samples_created >= 1

    # Verify event stream captured all stages
    event_types = [e.event_type for e in events_captured]
    assert EventType.MISSION_PROGRESS in event_types
