"""Integration Tests for Closed-Loop Idle Autonomous Training & User Interruption.

Sprint 15: Phase 9 (Autonomous Idle Training)
Story 15.1: Autonomous Training Orchestrator
Story 15.2: User Interruption & Resource Reclamation
Story 15.3: Crash Recovery & Resumption
"""

import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from nova.learning.schemas import EvidenceReference, SourceType, VerificationState
from nova.scheduler.idle_detector import IdleDetector, IdleDetectorConfig, UserActivityState
from nova.scheduler.interrupt_handler import InterruptionReason, TrainingInterruptHandler
from nova.scheduler.resource_manager import (
    BlockReason,
    HardwareSnapshot,
    HardwareTelemetryCollector,
    ResourceDecision,
    ResourceGovernor,
    ResourcePolicyConfig,
    ResourceState,
)
from nova.scheduler.training_scheduler import (
    TrainingScheduler,
    TrainingSchedulerConfig,
    TrainingSchedulerState,
)
from nova.training.adapter_registry import CandidateAdapterRegistry, CandidateStatus
from nova.training.candidate_collector import (
    CandidateCollector,
    CandidateSample,
    EligibleSource,
    ProvenanceRecord,
)


def create_sample(idx: int) -> CandidateSample:
    return CandidateSample(
        input_text=f"Synthetic integration training query number {idx} with high epistemic quality.",
        target_text=f"Synthetic integration verified completion response {idx} with verifiable evidence.",
        domain="coding",
        source_type=EligibleSource.VERIFIED_CORRECTION,
        provenance=ProvenanceRecord(
            source_type=EligibleSource.VERIFIED_CORRECTION,
            source_id=f"integ_source_{idx}",
            actor="sdet_tester",
            lineage_hash=f"sha_{idx:08x}",
        ),
        evidence=[
            EvidenceReference(
                source_type=SourceType.LOCAL_TOOL,
                snippet=f"Verification assertion proof {idx}",
                uri=f"test_{idx}.py",
                confidence=0.98,
            )
        ],
        verification_state=VerificationState.VERIFIED,
    )


@pytest.fixture
def integrated_scheduler(tmp_path: Path, learning_consented: dict):
    candidates_dir = tmp_path / "candidates"
    champion_dir = tmp_path / "champion"
    candidates_dir.mkdir()
    champion_dir.mkdir()

    (champion_dir / "adapter_config.json").write_text('{"base_model_name_or_path": "champion_model"}')
    (champion_dir / "adapter_model.bin").write_text('{"champion": true}')

    config = TrainingSchedulerConfig(
        min_curated_samples=3,
        max_training_steps=12,
        checkpoint_interval=4,
        candidates_dir=str(candidates_dir),
        champion_dir=str(champion_dir),
        interruption_latency_budget_ms=2500.0,
        **learning_consented,  # Sprint 43: training only runs with opt-in consent
    )

    collector = CandidateCollector()
    for i in range(1, 6):
        collector.add_sample(create_sample(i))

    # Mock telemetry collector that is completely green by default
    telemetry_mock = MagicMock(spec=HardwareTelemetryCollector)
    telemetry_mock.collect.return_value = HardwareSnapshot(
        idle_seconds=1500.0,
        user_activity_state=UserActivityState.IDLE_CONFIRMED,
        ac_connected=True,
        has_battery=True,
        battery_percent=92.0,
        gpu_available=True,
        gpu_temp_celsius=64.0,
        gpu_vram_free_gb=4.5,
        free_ram_gb=8.0,
        total_ram_gb=16.0,
        cpu_percent=15.0,
    )

    idle_mock = MagicMock(spec=IdleDetector)
    idle_mock.get_inactivity_seconds.return_value = 1500.0
    idle_mock.evaluate_state.return_value = UserActivityState.IDLE_CONFIRMED

    governor = ResourceGovernor(
        policy_config=ResourcePolicyConfig(),
        idle_detector=idle_mock,
        telemetry_collector=telemetry_mock,
    )

    registry = CandidateAdapterRegistry(
        base_dir=candidates_dir,
        champion_dir=champion_dir,
    )

    interrupt_handler = TrainingInterruptHandler(latency_budget_ms=2500.0)

    scheduler = TrainingScheduler(
        config=config,
        governor=governor,
        collector=collector,
        registry=registry,
        interrupt_handler=interrupt_handler,
    )

    return {
        "scheduler": scheduler,
        "governor": governor,
        "collector": collector,
        "registry": registry,
        "interrupt_handler": interrupt_handler,
        "candidates_dir": candidates_dir,
        "champion_dir": champion_dir,
    }


class TestIdleTrainingLoopIntegration:
    """Integration test suite for the autonomous idle training closed loop."""

    def test_e2e_complete_idle_training_cycle(self, integrated_scheduler):
        """TC-E2E-01: End-to-end execution of idle closed loop pipeline."""
        scheduler = integrated_scheduler["scheduler"]
        registry = integrated_scheduler["registry"]
        champion_dir = integrated_scheduler["champion_dir"]

        result = scheduler.run_cycle()

        assert result.state == TrainingSchedulerState.COMPLETED
        assert result.steps_completed == 12
        assert result.candidate_id is not None
        assert result.samples_passed_gate >= 3

        # Verify candidate exists in registry and has REGISTERED status
        candidate = registry.get_candidate(result.candidate_id)
        assert candidate.status == CandidateStatus.REGISTERED

        # Verify champion was NOT modified
        assert (champion_dir / "adapter_config.json").exists()
        assert (champion_dir / "adapter_model.bin").read_text() == '{"champion": true}'

    def test_e2e_user_interruption_and_resumption(self, integrated_scheduler):
        """TC-E2E-02: User input interrupts loop safely; resumes when idle returns."""
        scheduler = integrated_scheduler["scheduler"]
        interrupt_handler = integrated_scheduler["interrupt_handler"]

        # 1. Trigger interrupt on first step
        interrupt_handler.request_interrupt(InterruptionReason.USER_ACTIVITY)
        pause_result = scheduler.run_cycle()

        assert pause_result.state == TrainingSchedulerState.PAUSED
        assert pause_result.steps_completed >= 1
        assert interrupt_handler.is_inference_ready
        assert pause_result.interruption is not None
        assert pause_result.interruption["within_budget"] is True

        # 2. Re-trigger training resumption
        raw_samples = integrated_scheduler["collector"].list_samples()
        dataset_samples = [{"prompt": s.input_text, "completion": s.target_text,
             "source_type": s.source_type.value, "lineage_hash": s.provenance.lineage_hash} for s in raw_samples]

        resume_result = scheduler.resume_training(
            candidate_id=pause_result.candidate_id,
            dataset_samples=dataset_samples,
        )

        assert resume_result.state == TrainingSchedulerState.COMPLETED
        assert resume_result.steps_completed == 12

    def test_e2e_thermal_governor_interruption(self, integrated_scheduler):
        """TC-E2E-03: Thermal degradation reported by governor pauses training."""
        scheduler = integrated_scheduler["scheduler"]
        governor = integrated_scheduler["governor"]

        # Simulate governor evaluating thermal spike
        thermal_decision = ResourceDecision(
            state=ResourceState.BLOCKED,
            is_eligible=False,
            should_pause=True,
            reasons=[BlockReason.GPU_TEMPERATURE_EXCEEDED.value],
            metrics={"gpu_temp_celsius": 82.0},
        )

        # Trigger governor state callback
        scheduler._state = TrainingSchedulerState.TRAINING
        scheduler._on_governor_decision(thermal_decision)

        assert integrated_scheduler["interrupt_handler"].is_interrupted
        latest_event = integrated_scheduler["interrupt_handler"].get_latest_interruption()
        assert latest_event.reason == InterruptionReason.THERMAL_THROTTLE.value

    def test_e2e_latency_budget_measurement(self, integrated_scheduler):
        """TC-E2E-04: Interruption latency budget tracking and metric verification."""
        interrupt_handler = integrated_scheduler["interrupt_handler"]

        event = interrupt_handler.request_interrupt(InterruptionReason.CHAT_REQUEST)
        interrupt_handler.reclaim_resources()

        assert event.total_latency_ms is not None
        assert event.total_latency_ms <= 2500.0
        assert event.within_budget is True
