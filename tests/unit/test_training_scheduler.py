"""Unit Tests for TrainingScheduler, Champion Immutability, and Crash Recovery.

Sprint 15: Phase 9 (Autonomous Idle Training)
Story 15.1: Autonomous Training Orchestrator
Story 15.3: Crash Recovery & Resumption
"""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from nova.learning.schemas import EvidenceReference, SourceType, VerificationState
from nova.scheduler.idle_detector import UserActivityState
from nova.scheduler.interrupt_handler import TrainingInterruptHandler
from nova.scheduler.resource_manager import (
    HardwareSnapshot,
    ResourceDecision,
    ResourceGovernor,
    ResourceState,
)
from nova.scheduler.training_scheduler import (
    TrainingScheduler,
    TrainingSchedulerConfig,
    TrainingSchedulerState,
)
from nova.training.adapter_registry import (
    CandidateAdapterRegistry,
    CandidateStatus,
    ChampionImmutabilityError,
)
from nova.training.candidate_collector import (
    CandidateCollector,
    CandidateSample,
    EligibleSource,
    ProvenanceRecord,
)
from nova.training.quality_gate import QualityGate


def create_sample(text_id: int) -> CandidateSample:
    """Helper to create valid CandidateSample instances for testing."""
    return CandidateSample(
        input_text=f"Explain concept {text_id} clearly and with detailed technical context.",
        target_text=f"Concept {text_id} represents an architectural mechanism designed for safety.",
        domain="general",
        source_type=EligibleSource.VERIFIED_CORRECTION,
        provenance=ProvenanceRecord(
            source_type=EligibleSource.VERIFIED_CORRECTION,
            source_id=f"src_{text_id}",
            actor="expert_user",
            lineage_hash=f"hash_{text_id:04d}",
        ),
        evidence=[
            EvidenceReference(
                source_type=SourceType.USER_CORRECTION,
                snippet=f"Snippet proof {text_id}",
                uri=f"doc://{text_id}",
                confidence=0.95,
            )
        ],
        verification_state=VerificationState.VERIFIED,
    )


@pytest.fixture
def mock_governor() -> ResourceGovernor:
    gov = MagicMock(spec=ResourceGovernor)
    gov.evaluate.return_value = ResourceDecision(
        state=ResourceState.READY,
        is_eligible=True,
        should_pause=False,
        reasons=[],
        metrics={"idle_seconds": 1300.0},
    )
    return gov


@pytest.fixture
def test_env(tmp_path: Path, learning_consented: dict):
    candidates_dir = tmp_path / "candidates"
    champion_dir = tmp_path / "champion"
    candidates_dir.mkdir()
    champion_dir.mkdir()

    # Create dummy champion adapter files
    (champion_dir / "adapter_config.json").write_text('{"base_model_name_or_path": "champion"}')
    (champion_dir / "adapter_model.bin").write_text('{"weights": "champion_v1"}')

    config = TrainingSchedulerConfig(
        min_curated_samples=3,
        max_training_steps=10,
        checkpoint_interval=5,
        candidates_dir=str(candidates_dir),
        champion_dir=str(champion_dir),
        **learning_consented,  # Sprint 43: training only runs with opt-in consent
    )
    registry = CandidateAdapterRegistry(
        base_dir=candidates_dir,
        champion_dir=champion_dir,
    )
    interrupt_handler = TrainingInterruptHandler(latency_budget_ms=2500.0)

    return {
        "config": config,
        "registry": registry,
        "interrupt_handler": interrupt_handler,
        "candidates_dir": candidates_dir,
        "champion_dir": champion_dir,
    }


class TestTrainingScheduler:
    """Unit test suite for TrainingScheduler."""

    def test_full_idle_training_flow(self, mock_governor, test_env):
        """TC-SCHED-01: Full autonomous idle training cycle runs to completion."""
        samples = [create_sample(i) for i in range(1, 4)]
        collector = MagicMock(spec=CandidateCollector)
        collector.list_samples.return_value = samples

        scheduler = TrainingScheduler(
            config=test_env["config"],
            governor=mock_governor,
            collector=collector,
            registry=test_env["registry"],
            interrupt_handler=test_env["interrupt_handler"],
        )

        result = scheduler.run_cycle()

        assert result.state == TrainingSchedulerState.COMPLETED
        assert result.steps_completed == 10
        assert result.candidate_id is not None
        assert result.registered_metadata is not None
        assert result.registered_metadata["status"] == "REGISTERED"

    def test_champion_immutability_guarantee(self, mock_governor, test_env):
        """TC-SCHED-02: Champion model files remain 100% untouched and identical."""
        champ_cfg_before = (test_env["champion_dir"] / "adapter_config.json").read_text()
        champ_bin_before = (test_env["champion_dir"] / "adapter_model.bin").read_text()

        samples = [create_sample(i) for i in range(1, 4)]
        scheduler = TrainingScheduler(
            config=test_env["config"],
            governor=mock_governor,
            registry=test_env["registry"],
            interrupt_handler=test_env["interrupt_handler"],
        )
        scheduler.run_cycle(candidate_samples_override=samples)

        champ_cfg_after = (test_env["champion_dir"] / "adapter_config.json").read_text()
        champ_bin_after = (test_env["champion_dir"] / "adapter_model.bin").read_text()

        assert champ_cfg_before == champ_cfg_after
        assert champ_bin_before == champ_bin_after

    def test_non_promotion_guarantee(self, mock_governor, test_env):
        """TC-SCHED-03: Trained candidate is registered as REGISTERED without auto-promotion."""
        samples = [create_sample(i) for i in range(1, 4)]
        scheduler = TrainingScheduler(
            config=test_env["config"],
            governor=mock_governor,
            registry=test_env["registry"],
            interrupt_handler=test_env["interrupt_handler"],
        )
        result = scheduler.run_cycle(candidate_samples_override=samples)

        candidate = test_env["registry"].get_candidate(result.candidate_id)
        assert candidate.status == CandidateStatus.REGISTERED

    def test_insufficient_samples_skips_training(self, mock_governor, test_env):
        """TC-SCHED-04: Insufficient candidate samples skips training and logs reason."""
        collector = MagicMock(spec=CandidateCollector)
        collector.list_samples.return_value = [create_sample(1)]  # Only 1 sample (< 3 min)

        scheduler = TrainingScheduler(
            config=test_env["config"],
            governor=mock_governor,
            collector=collector,
            registry=test_env["registry"],
            interrupt_handler=test_env["interrupt_handler"],
        )
        result = scheduler.run_cycle()

        assert result.state == TrainingSchedulerState.IDLE_EVALUATION
        assert any("INSUFFICIENT_SAMPLES" in r for r in result.reasons)

    def test_quality_gate_rejection_aborts_run(self, mock_governor, test_env):
        """TC-SCHED-05: When samples fail quality gate, cycle aborts gracefully."""
        # Create contradicted sample that fails quality gate
        bad_sample = CandidateSample(
            input_text="Contradicted input text premise",
            target_text="Invalid rejected completion text",
            domain="corrections",
            source_type=EligibleSource.VERIFIED_CORRECTION,
            provenance=ProvenanceRecord(
                source_type=EligibleSource.VERIFIED_CORRECTION,
                source_id="src_bad",
                actor="untrusted",
                lineage_hash="hash_bad",
            ),
            verification_state=VerificationState.CONTRADICTED,
        )

        scheduler = TrainingScheduler(
            config=test_env["config"],
            governor=mock_governor,
            registry=test_env["registry"],
            interrupt_handler=test_env["interrupt_handler"],
        )
        result = scheduler.run_cycle(candidate_samples_override=[bad_sample, bad_sample, bad_sample])

        assert result.state == TrainingSchedulerState.ABORTED
        assert any("QUALITY_GATE_REJECTION" in r for r in result.reasons)

    def test_non_idle_governor_prevents_training(self, test_env):
        """TC-SCHED-06: Governor reporting ACTIVE or BLOCKED prevents training cycle."""
        active_governor = MagicMock(spec=ResourceGovernor)
        active_governor.evaluate.return_value = ResourceDecision(
            state=ResourceState.ACTIVE,
            is_eligible=False,
            should_pause=False,
            reasons=["USER_ACTIVE"],
            metrics={"idle_seconds": 5.0},
        )

        scheduler = TrainingScheduler(
            config=test_env["config"],
            governor=active_governor,
            registry=test_env["registry"],
            interrupt_handler=test_env["interrupt_handler"],
        )
        result = scheduler.run_cycle()

        assert result.state == TrainingSchedulerState.IDLE_EVALUATION
        assert "USER_ACTIVE" in result.reasons

    def test_user_interruption_pauses_and_saves_checkpoint(self, mock_governor, test_env):
        """TC-INTR-01 & TC-INTR-02: Interrupt during training pauses at safe checkpoint."""
        samples = [create_sample(i) for i in range(1, 4)]
        scheduler = TrainingScheduler(
            config=test_env["config"],
            governor=mock_governor,
            registry=test_env["registry"],
            interrupt_handler=test_env["interrupt_handler"],
        )

        # Simulate user interruption
        test_env["interrupt_handler"].request_interrupt("USER_ACTIVITY")

        result = scheduler.run_cycle(candidate_samples_override=samples)

        assert result.state == TrainingSchedulerState.PAUSED
        assert result.steps_completed >= 1
        assert result.checkpoint_path is not None
        assert "PAUSED" in result.reasons[0]
        assert test_env["interrupt_handler"].is_inference_ready

    def test_resume_training_from_checkpoint(self, mock_governor, test_env):
        """TC-REC-01: Resume training continues from saved checkpoint step to completion."""
        samples = [create_sample(i) for i in range(1, 4)]
        scheduler = TrainingScheduler(
            config=test_env["config"],
            governor=mock_governor,
            registry=test_env["registry"],
            interrupt_handler=test_env["interrupt_handler"],
        )

        # 1. Run and pause at step 1
        test_env["interrupt_handler"].request_interrupt("USER_ACTIVITY")
        initial_result = scheduler.run_cycle(candidate_samples_override=samples)
        candidate_id = initial_result.candidate_id

        # 2. Resume candidate run
        formatted_dataset = [
            {"prompt": s.input_text, "completion": s.target_text,
             "source_type": s.source_type.value, "lineage_hash": s.provenance.lineage_hash} for s in samples
        ]
        resume_result = scheduler.resume_training(
            candidate_id=candidate_id,
            dataset_samples=formatted_dataset,
        )

        assert resume_result.state == TrainingSchedulerState.COMPLETED
        assert resume_result.steps_completed == 10
        candidate_meta = test_env["registry"].get_candidate(candidate_id)
        assert "resumed" in candidate_meta.tags

    def test_crash_recovery_quarantines_corrupt_folders(self, test_env):
        """TC-REC-02 & TC-REC-03: Corrupt empty or malformed folders quarantined safely."""
        corrupt_dir = test_env["candidates_dir"] / "candidate_corrupted_crash"
        corrupt_dir.mkdir()

        scheduler = TrainingScheduler(
            config=test_env["config"],
            registry=test_env["registry"],
        )

        recovery_summary = scheduler.recover_from_crash()

        assert "candidate_corrupted_crash" in recovery_summary["quarantined_candidates"]
        assert recovery_summary["champion_intact"] is True
        assert (test_env["candidates_dir"] / "quarantine" / "candidate_corrupted_crash").exists()
