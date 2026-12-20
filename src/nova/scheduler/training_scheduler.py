"""Nova Autonomous Training Scheduler & Closed-Loop Pipeline Orchestrator.

Sprint 15: Phase 9 (Autonomous Idle Training)
Story 15.1: Autonomous Training Orchestrator
Story 15.2: User Interruption & Resource Reclamation
Story 15.3: Crash Recovery & Resumption

Orchestrates background fine-tuning when the system is confirmed idle, enforcing
strict champion model immutability, cooperative user interruption at safe checkpoint
boundaries, resource reclamation, and clean crash recovery.
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import shutil
import time
from collections import Counter
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import yaml
from pydantic import BaseModel, Field

from nova.scheduler.idle_detector import IdleDetector
from nova.scheduler.learning_gate import (
    row_digest,
    ConsentStore,
    CycleCapReached,
    CycleLedger,
    HeldOutGuard,
    LearningBusyError,
    LearningConsent,
    LearningGate,
)
from nova.scheduler.interrupt_handler import (
    InterruptionEvent,
    InterruptionReason,
    TrainingInterruptHandler,
)
from nova.scheduler.resource_manager import (
    BlockReason,
    ResourceDecision,
    ResourceGovernor,
    ResourceState,
)
from nova.training.adapter_registry import (
    CandidateAdapterRegistry,
    CandidateMetadata,
    CandidateStatus,
    ChampionImmutabilityError,
)
from nova.training.candidate_collector import CandidateCollector, CandidateSample
from nova.training.dataset import CuratedDataset, DatasetCurator
from nova.training.qlora import (
    CheckpointCorruptionError,
    QLoRAConfig,
    QLoRATrainer,
    TrainingInterruptedError,
    TrainingRunManifest,
    TrainingStepTelemetry,
)
from nova.training.quality_gate import GateResult, QualityGate

logger = logging.getLogger(__name__)


# ============================================================================
# Enums & Configuration Models
# ============================================================================

class TrainingSchedulerState(str, Enum):
    """Lifecycle states of the autonomous training scheduler."""

    DISABLED = "DISABLED"
    IDLE_EVALUATION = "IDLE_EVALUATION"
    CURATING = "CURATING"
    VALIDATING = "VALIDATING"
    TRAINING = "TRAINING"
    CHECKPOINTING = "CHECKPOINTING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    ABORTED = "ABORTED"
    FAILED = "FAILED"


class TrainingSchedulerConfig(BaseModel):
    """Configuration settings for the autonomous idle training scheduler."""

    # Dataset & Curation Thresholds
    min_curated_samples: int = Field(
        default=5,
        ge=1,
        description="Minimum validated candidate samples required to trigger training.",
    )
    quality_score_threshold: float = Field(
        default=0.70,
        ge=0.0,
        le=1.0,
        description="Minimum composite quality score required to clear the quality gate.",
    )

    # Training Parameters
    base_model_name_or_path: str = Field(
        default="cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        description="Base model Hugging Face ID or safetensors path.",
    )
    max_training_steps: int = Field(
        default=50,
        ge=1,
        description="Total training steps per candidate run.",
    )
    checkpoint_interval: int = Field(
        default=10,
        ge=1,
        description="Frequency of intermediate checkpoint saves in steps.",
    )
    lora_r: int = Field(default=8, ge=1, le=64, description="LoRA rank dimension.")
    lora_alpha: int = Field(default=16, ge=1, le=128, description="LoRA alpha scaling factor.")
    max_vram_gb: float = Field(default=5.5, ge=2.0, le=24.0, description="VRAM budget limit in GB.")

    # Interruption & SLA
    interruption_latency_budget_ms: float = Field(
        default=2500.0,
        ge=100.0,
        description="Maximum permissible latency budget for user interruption and inference restoration.",
    )

    # Directories
    candidates_dir: str = Field(default="models/candidates", description="Path to candidate adapters directory.")
    champion_dir: str = Field(default="models/champion", description="Path to immutable champion directory.")

    # Opt-in learning gate (Sprint 43)
    consent_path: str = Field(default="config/learning_consent.json",
                              description="Operator consent for the learning loop; absent means off.")
    ledger_path: str = Field(default="models/learning/ledger.jsonl",
                             description="Append-only audit of learning cycles and their daily cap.")
    heldout_dataset_dir: Optional[str] = Field(
        default=None,
        description="Exported Sprint 38 benchmark used to keep held-out entities out of training; required.",
    )


class TrainingCycleResult(BaseModel):
    """Execution summary for a single autonomous training cycle."""

    cycle_id: str
    state: TrainingSchedulerState
    started_at_utc: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    completed_at_utc: Optional[str] = None
    candidate_id: Optional[str] = None
    samples_curated: int = 0
    samples_passed_gate: int = 0
    steps_completed: int = 0
    checkpoint_path: Optional[str] = None
    registered_metadata: Optional[Dict[str, Any]] = None
    interruption: Optional[Dict[str, Any]] = None
    reasons: List[str] = Field(default_factory=list)
    error_message: Optional[str] = None
    consent_id: Optional[str] = None
    consent_version: Optional[int] = None
    attempt_id: Optional[str] = None
    dropped_samples: Dict[str, int] = Field(default_factory=dict)
    lineage_hashes: List[str] = Field(default_factory=list)


# ============================================================================
# Autonomous Training Scheduler
# ============================================================================

class TrainingScheduler:
    """Closed-loop autonomous idle training orchestrator.
    
    Coordinates the pipeline:
    `IDLE_CONFIRMED` -> `CURATING` -> `VALIDATING` -> `TRAINING` -> `CHECKPOINTING` -> `PHASE 10 HANDOFF`.
    
    Guarantees:
    1. The champion model remains completely immutable and read-only.
    2. User interaction receives absolute primacy with cooperative interruption.
    3. Interrupted training runs save safe checkpoints and can resume deterministically.
    4. Candidates are registered as `REGISTERED` for Phase 10 evaluation without auto-promotion.
    """

    def __init__(
        self,
        config: Optional[TrainingSchedulerConfig] = None,
        governor: Optional[ResourceGovernor] = None,
        collector: Optional[CandidateCollector] = None,
        curator: Optional[DatasetCurator] = None,
        quality_gate: Optional[QualityGate] = None,
        registry: Optional[CandidateAdapterRegistry] = None,
        interrupt_handler: Optional[TrainingInterruptHandler] = None,
        learning_gate: Optional[LearningGate] = None,
    ) -> None:
        self.config = config or TrainingSchedulerConfig()
        self.learning_gate = learning_gate or LearningGate(
            ConsentStore(self.config.consent_path),
            CycleLedger(self.config.ledger_path),
            self.config.heldout_dataset_dir,
        )
        self.governor = governor or ResourceGovernor()
        self.collector = collector or CandidateCollector()
        self.curator = curator or DatasetCurator()
        self.quality_gate = quality_gate or QualityGate()
        self.registry = registry or CandidateAdapterRegistry(
            base_dir=self.config.candidates_dir,
            champion_dir=self.config.champion_dir,
        )
        self.interrupt_handler = interrupt_handler or TrainingInterruptHandler(
            latency_budget_ms=self.config.interruption_latency_budget_ms
        )

        self._state: TrainingSchedulerState = TrainingSchedulerState.IDLE_EVALUATION
        self._current_trainer: Optional[QLoRATrainer] = None
        self._active_candidate_id: Optional[str] = None
        self._cycle_history: List[TrainingCycleResult] = []

        # Wire up governor state callback to trigger interrupt handler on user activity or thermal pause
        self.governor.register_state_callback(self._on_governor_decision)

    @classmethod
    def from_config_file(cls, config_path: Union[str, Path]) -> TrainingScheduler:
        """Construct a TrainingScheduler from a YAML configuration file."""
        path = Path(config_path)
        if not path.exists():
            raise FileNotFoundError(f"Configuration file not found: {path}")

        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        scheduler_data = data.get("training_scheduler", {})
        config = TrainingSchedulerConfig(**scheduler_data)
        governor = ResourceGovernor.from_config_file(path)
        return cls(config=config, governor=governor)

    @property
    def state(self) -> TrainingSchedulerState:
        """Return the current scheduler execution state."""
        return self._state

    def _on_governor_decision(self, decision: ResourceDecision) -> None:
        """Handle governor evaluation callbacks to pause active training if conditions degrade."""
        if self._state == TrainingSchedulerState.TRAINING:
            if decision.state == ResourceState.ACTIVE:
                logger.warning("User activity detected by governor. Requesting training interruption.")
                self.interrupt_handler.request_interrupt(
                    reason=InterruptionReason.USER_ACTIVITY,
                    details={"decision_reasons": decision.reasons},
                )
            elif decision.should_pause:
                logger.warning(f"Resource policy violated ({decision.reasons}). Requesting training pause.")
                reason = (
                    InterruptionReason.THERMAL_THROTTLE
                    if any("GPU" in r for r in decision.reasons)
                    else InterruptionReason.BATTERY_LOW
                )
                self.interrupt_handler.request_interrupt(
                    reason=reason,
                    details={"decision_reasons": decision.reasons},
                )

    def generate_candidate_id(self) -> str:
        """Generate a collision-resistant timestamped candidate adapter identifier."""
        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
        return f"candidate_{timestamp}"

    def interrupt_training(
        self,
        reason: Union[InterruptionReason, str] = InterruptionReason.USER_ACTIVITY,
    ) -> InterruptionEvent:
        """Explicitly request cooperative interruption of active background training."""
        return self.interrupt_handler.request_interrupt(reason=reason)

    def run_cycle(
        self,
        candidate_samples_override: Optional[List[CandidateSample]] = None,
    ) -> TrainingCycleResult:
        """Execute one complete closed-loop autonomous training cycle if conditions permit.

        Pipeline Steps:
        1. Idle Evaluation (Governor check)
        2. Dataset Curation
        3. Quality Gate Validation
        4. Candidate Model Setup (Champion isolation)
        5. QLoRA Training with cooperative interrupt token
        6. Safe Checkpointing & Registry Registration (Status: REGISTERED, not PROMOTED)
        """
        cycle_id = f"cycle_{int(time.time() * 1000)}"
        result = TrainingCycleResult(
            cycle_id=cycle_id,
            state=TrainingSchedulerState.IDLE_EVALUATION,
        )

        # Step 0: Opt-in gate (Sprint 43). Nothing below runs without a valid consent and guard.
        consent, guard = self._open_gate(result)
        if consent is None or guard is None:
            return result
        try:
            return self._gated_cycle(result, consent, guard, candidate_samples_override)
        finally:
            try:
                if result.attempt_id or result.samples_curated:
                    self.learning_gate.ledger.record_outcome(**self._audit(result))
            finally:
                self.learning_gate.ledger.end_cycle()

    def _open_gate(self, result: TrainingCycleResult) -> Tuple[Optional[LearningConsent], Optional[HeldOutGuard]]:
        consent, problem = self.learning_gate.consent_store.check()
        guard: Optional[HeldOutGuard] = None
        if consent is not None:
            guard, problem = self.learning_gate.guard()
        if consent is None or guard is None:
            result.state = TrainingSchedulerState.DISABLED
            result.reasons.append(problem or "learning is off")
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self._state = TrainingSchedulerState.DISABLED
            return None, None
        try:
            self.learning_gate.ledger.begin_cycle()
        except LearningBusyError as e:
            result.state = TrainingSchedulerState.ABORTED
            result.reasons.append(f"BUSY: {e}")
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return None, None
        result.consent_id, result.consent_version = consent.consent_id, consent.version
        return consent, guard

    def _consent_abort(self, result: TrainingCycleResult, where: str) -> TrainingCycleResult:
        result.state = TrainingSchedulerState.ABORTED
        result.reasons.append(f"CONSENT_CHANGED: consent was revoked, expired or replaced {where}; nothing registered")
        result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self._state = TrainingSchedulerState.ABORTED
        return result

    @staticmethod
    def _audit(result: TrainingCycleResult) -> Dict[str, Any]:
        return {
            "cycle_id": result.cycle_id, "attempt_id": result.attempt_id, "consent_id": result.consent_id,
            "consent_version": result.consent_version, "state": result.state.value,
            "samples_curated": result.samples_curated, "samples_passed_gate": result.samples_passed_gate,
            "dropped_samples": result.dropped_samples, "candidate_id": result.candidate_id,
            "registered": result.registered_metadata is not None, "reasons": list(result.reasons),
            "lineage_hashes": sorted(result.lineage_hashes),
        }

    def _gated_cycle(
        self,
        result: TrainingCycleResult,
        consent: LearningConsent,
        guard: HeldOutGuard,
        candidate_samples_override: Optional[List[CandidateSample]],
    ) -> TrainingCycleResult:
        gate = self.learning_gate

        # --------------------------------------------------------------------
        # Step 1: Idle & Resource Evaluation
        # --------------------------------------------------------------------
        decision = self.governor.evaluate(current_job_running=False)
        if not decision.is_eligible or decision.state != ResourceState.READY:
            result.state = TrainingSchedulerState.IDLE_EVALUATION
            result.reasons = decision.reasons
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self._state = TrainingSchedulerState.IDLE_EVALUATION
            logger.info(f"Idle evaluation not eligible for training: {decision.state.value} ({decision.reasons})")
            return result

        # Reset interrupt handler for new run only if not currently flagged
        if not self.interrupt_handler.is_interrupted:
            self.interrupt_handler.reset()

        # --------------------------------------------------------------------
        # Step 2: Sample Curation
        # --------------------------------------------------------------------
        self._state = TrainingSchedulerState.CURATING
        raw_samples = candidate_samples_override or self.collector.list_samples()
        kept: List[CandidateSample] = []
        dropped: Counter = Counter()
        for sample in raw_samples:
            why = gate.scope_problem(consent, sample) or guard.problem(sample)
            if why:
                dropped[why] += 1
            else:
                kept.append(sample)
        result.dropped_samples = dict(dropped)
        raw_samples = kept

        if len(raw_samples) < self.config.min_curated_samples:
            result.state = TrainingSchedulerState.IDLE_EVALUATION
            result.samples_curated = len(raw_samples)
            result.reasons.append(
                f"INSUFFICIENT_SAMPLES: Found {len(raw_samples)}, minimum required is {self.config.min_curated_samples}"
            )
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self._state = TrainingSchedulerState.IDLE_EVALUATION
            logger.info(result.reasons[-1])
            return result

        # --------------------------------------------------------------------
        # Step 3: Quality Gate Validation
        # --------------------------------------------------------------------
        self._state = TrainingSchedulerState.VALIDATING
        validated_samples: List[Dict[str, Any]] = []

        for sample in raw_samples:
            gate_result = self.quality_gate.evaluate(sample)
            if gate_result.passed and gate_result.quality_score >= self.config.quality_score_threshold:
                target_sample = gate_result.scrubbed_sample or sample
                validated_samples.append({
                    "prompt": target_sample.input_text,
                    "completion": target_sample.target_text,
                    "domain": target_sample.domain,
                    "source_type": target_sample.source_type.value,
                    "lineage_hash": target_sample.provenance.lineage_hash,
                })

        result.samples_curated = len(raw_samples)
        result.samples_passed_gate = len(validated_samples)

        if len(validated_samples) < self.config.min_curated_samples:
            result.state = TrainingSchedulerState.ABORTED
            result.reasons.append(
                f"QUALITY_GATE_REJECTION: Only {len(validated_samples)}/{len(raw_samples)} samples passed quality gate "
                f"(threshold: {self.config.quality_score_threshold})"
            )
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self._state = TrainingSchedulerState.ABORTED
            logger.warning(result.reasons[-1])
            return result

        result.lineage_hashes = [s["lineage_hash"] for s in validated_samples]

        # Re-check consent, then count this attempt against the daily cap before any training starts.
        if not gate.still_valid(consent):
            return self._consent_abort(result, "before training")
        try:
            result.attempt_id = gate.ledger.claim(consent)
        except (CycleCapReached, LearningBusyError) as e:
            result.state = TrainingSchedulerState.ABORTED
            result.reasons.append(f"CAP: {e}")
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self._state = TrainingSchedulerState.ABORTED
            return result

        # --------------------------------------------------------------------
        # Step 4: Candidate Setup (Champion Immutability Isolation)
        # --------------------------------------------------------------------
        candidate_id = self.generate_candidate_id()
        self._active_candidate_id = candidate_id
        result.candidate_id = candidate_id
        gate.ledger.record_training_start(consent, result.attempt_id, candidate_id, validated_samples)

        # Verify candidate directory does not overlap champion
        candidate_target_dir = Path(self.config.candidates_dir) / candidate_id
        if str(candidate_target_dir).lower() == str(Path(self.config.champion_dir)).lower():
            raise ChampionImmutabilityError("Illegal operation: Candidate directory targets champion storage.")

        qlora_config = QLoRAConfig(
            base_model_name_or_path=self.config.base_model_name_or_path,
            max_steps=self.config.max_training_steps,
            save_steps=self.config.checkpoint_interval,
            lora_r=self.config.lora_r,
            lora_alpha=self.config.lora_alpha,
            max_vram_gb=self.config.max_vram_gb,
        )

        trainer = QLoRATrainer(
            config=qlora_config,
            candidate_id=candidate_id,
            output_dir=self.config.candidates_dir,
        )
        self._current_trainer = trainer

        # --------------------------------------------------------------------
        # Step 5: Training Loop with Cooperative Interruption
        # --------------------------------------------------------------------
        self._state = TrainingSchedulerState.TRAINING
        try:
            manifest = trainer.train(
                dataset_samples=validated_samples,
                should_stop=lambda: self.interrupt_handler.is_interrupted or not gate.still_valid(consent),
                interrupt_callback=lambda step, ckpt: self.interrupt_handler.notify_step_boundary(step, ckpt),
            )

            # ----------------------------------------------------------------
            # Step 6: Completion & Phase 10 Candidate Registration
            # ----------------------------------------------------------------
            self._state = TrainingSchedulerState.CHECKPOINTING
            result.steps_completed = trainer.current_step
            result.checkpoint_path = str(candidate_target_dir)

            # Final check and registration share the consent lock, so a revocation lands before or after both.
            with gate.consent_store.locked():
                if not gate.still_valid(consent):
                    return self._consent_abort(result, "after training")
                # Register into Candidate Registry as REGISTERED (Never auto-promoted)
                meta = self.registry.register_candidate(
                    candidate_id=candidate_id,
                    adapter_source_dir=candidate_target_dir,
                    base_model_name_or_path=self.config.base_model_name_or_path,
                    training_manifest=manifest.model_dump(),
                    tags=["autonomous_idle", "qlora", "phase_9"],
                )

            result.state = TrainingSchedulerState.COMPLETED
            result.registered_metadata = meta.model_dump()
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self._state = TrainingSchedulerState.COMPLETED
            logger.info(f"Autonomous candidate training completed successfully: {candidate_id}")

        except TrainingInterruptedError as e:
            # ----------------------------------------------------------------
            # User Interruption Handling (Story 15.2)
            # ----------------------------------------------------------------
            self._state = TrainingSchedulerState.PAUSED
            result.state = TrainingSchedulerState.PAUSED
            result.steps_completed = trainer.current_step
            result.checkpoint_path = str(candidate_target_dir / f"checkpoint-{trainer.current_step}")
            result.reasons.append(f"PAUSED: {e}")

            # Reclaim resources and restore inference capacity
            self.interrupt_handler.reclaim_resources()
            interruption_event = self.interrupt_handler.get_latest_interruption()
            if interruption_event:
                result.interruption = interruption_event.model_dump()

            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            logger.warning(f"Autonomous training cycle paused gracefully at step {trainer.current_step}")
            if not gate.still_valid(consent):
                self._consent_abort(result, "during training")

        except Exception as e:
            self._state = TrainingSchedulerState.FAILED
            result.state = TrainingSchedulerState.FAILED
            result.error_message = str(e)
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self.interrupt_handler.reclaim_resources()
            logger.error(f"Training cycle failed with error: {e}", exc_info=True)

        finally:
            self._cycle_history.append(result)

        return result

    def resume_training(
        self,
        candidate_id: str,
        dataset_samples: List[Dict[str, Any]],
    ) -> TrainingCycleResult:
        """Resume an interrupted candidate training run from its latest safe checkpoint (Story 15.3)."""
        candidate_dir = Path(self.config.candidates_dir) / candidate_id
        if not candidate_dir.exists():
            raise FileNotFoundError(f"Candidate directory not found: {candidate_dir}")

        # Find latest checkpoint
        checkpoints = sorted(
            [d for d in candidate_dir.iterdir() if d.is_dir() and d.name.startswith("checkpoint-")],
            key=lambda d: int(d.name.split("-")[1]),
        )
        if not checkpoints:
            raise CheckpointCorruptionError(f"No checkpoint found in candidate directory: {candidate_dir}")

        latest_ckpt = checkpoints[-1]
        cycle_id = f"resume_{candidate_id}_{int(time.time() * 1000)}"
        result = TrainingCycleResult(
            cycle_id=cycle_id,
            state=TrainingSchedulerState.TRAINING,
            candidate_id=candidate_id,
        )

        # A resumed run is gated exactly like a new cycle (Sprint 43).
        consent, guard = self._open_gate(result)
        if consent is None or guard is None:
            return result
        try:
            return self._gated_resume(result, consent, guard, candidate_id, candidate_dir, latest_ckpt,
                                      dataset_samples)
        finally:
            try:
                self.learning_gate.ledger.record_outcome(**self._audit(result))
            finally:
                self.learning_gate.ledger.end_cycle()

    def _gated_resume(
        self,
        result: TrainingCycleResult,
        consent: LearningConsent,
        guard: HeldOutGuard,
        candidate_id: str,
        candidate_dir: Path,
        latest_ckpt: Path,
        dataset_samples: List[Dict[str, Any]],
    ) -> TrainingCycleResult:
        gate = self.learning_gate
        origin = gate.ledger.training_provenance(candidate_id)
        if origin is None or not origin.get("row_digests") or (
                origin.get("consent_id"), origin.get("consent_version")) != (consent.consent_id, consent.version):
            result.state = TrainingSchedulerState.ABORTED
            result.reasons.append(
                "PROVENANCE: this checkpoint was not produced under the current consent (or has no record); "
                "start a new cycle instead of resuming"
            )
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return result
        original_rows = set(origin["row_digests"])
        allowed = {s.value for s in consent.allowed_sources}
        kept: List[Dict[str, Any]] = []
        dropped: Counter = Counter()
        for sample in dataset_samples:
            if row_digest(sample) not in original_rows:
                dropped["not an unchanged input of the paused run"] += 1
            elif sample.get("source_type") not in allowed:
                dropped["source is not in the consent"] += 1
            elif guard.problem_text(f"{sample.get('prompt', '')}\n{sample.get('completion', '')}"):
                dropped["mentions a held-out benchmark entity"] += 1
            else:
                kept.append(sample)
        result.dropped_samples = dict(dropped)
        # As in run_cycle, curated counts samples left after the consent and held-out filters.
        result.samples_curated = len(kept)
        result.samples_passed_gate = len(kept)
        result.lineage_hashes = [str(s.get("lineage_hash")) for s in kept]
        dataset_samples = kept
        if not kept:
            result.state = TrainingSchedulerState.ABORTED
            result.reasons.append("NO_SAMPLES: nothing left after the consent and held-out filters")
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return result
        try:
            result.attempt_id = gate.ledger.claim(consent)
        except (CycleCapReached, LearningBusyError) as e:
            result.state = TrainingSchedulerState.ABORTED
            result.reasons.append(f"CAP: {e}")
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return result

        self.interrupt_handler.reset()
        self._state = TrainingSchedulerState.TRAINING

        qlora_config = QLoRAConfig(
            base_model_name_or_path=self.config.base_model_name_or_path,
            max_steps=self.config.max_training_steps,
            save_steps=self.config.checkpoint_interval,
            lora_r=self.config.lora_r,
            lora_alpha=self.config.lora_alpha,
            max_vram_gb=self.config.max_vram_gb,
        )

        trainer = QLoRATrainer(
            config=qlora_config,
            candidate_id=candidate_id,
            output_dir=self.config.candidates_dir,
        )
        self._current_trainer = trainer

        # Restore checkpoint state
        start_step = trainer.resume_from_checkpoint(latest_ckpt)
        logger.info(f"Resumed candidate {candidate_id} from step {start_step} ({latest_ckpt})")

        try:
            manifest = trainer.train(
                dataset_samples=dataset_samples,
                should_stop=lambda: self.interrupt_handler.is_interrupted or not gate.still_valid(consent),
                interrupt_callback=lambda step, ckpt: self.interrupt_handler.notify_step_boundary(step, ckpt),
            )

            self._state = TrainingSchedulerState.CHECKPOINTING
            result.steps_completed = trainer.current_step
            result.checkpoint_path = str(candidate_dir)

            with gate.consent_store.locked():
                if not gate.still_valid(consent):
                    return self._consent_abort(result, "after training")
                meta = self.registry.register_candidate(
                    candidate_id=candidate_id,
                    adapter_source_dir=candidate_dir,
                    base_model_name_or_path=self.config.base_model_name_or_path,
                    training_manifest=manifest.model_dump(),
                    tags=["resumed", "qlora", "phase_9"],
                    overwrite=True,
                )

            result.state = TrainingSchedulerState.COMPLETED
            result.registered_metadata = meta.model_dump()
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self._state = TrainingSchedulerState.COMPLETED
            logger.info(f"Resumed candidate training completed: {candidate_id}")

        except TrainingInterruptedError as e:
            self._state = TrainingSchedulerState.PAUSED
            result.state = TrainingSchedulerState.PAUSED
            result.steps_completed = trainer.current_step
            result.checkpoint_path = str(candidate_dir / f"checkpoint-{trainer.current_step}")
            result.reasons.append(f"PAUSED: {e}")

            self.interrupt_handler.reclaim_resources()
            interruption_event = self.interrupt_handler.get_latest_interruption()
            if interruption_event:
                result.interruption = interruption_event.model_dump()

            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            if not gate.still_valid(consent):
                self._consent_abort(result, "during training")

        except Exception as e:
            self._state = TrainingSchedulerState.FAILED
            result.state = TrainingSchedulerState.FAILED
            result.error_message = str(e)
            result.completed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self.interrupt_handler.reclaim_resources()
            logger.error(f"Resumed training failed: {e}", exc_info=True)

        finally:
            self._cycle_history.append(result)

        return result

    def recover_from_crash(self) -> Dict[str, Any]:
        """Scan candidate storage, quarantine corrupted runs, and recover valid checkpoints (Story 15.3)."""
        candidates_path = Path(self.config.candidates_dir)
        candidates_path.mkdir(parents=True, exist_ok=True)

        recovered: List[str] = []
        quarantined: List[str] = []

        for candidate_folder in candidates_path.iterdir():
            if not candidate_folder.is_dir() or candidate_folder.name == "quarantine":
                continue

            manifest_file = candidate_folder / "training_run_manifest.json"
            checkpoints = [d for d in candidate_folder.iterdir() if d.is_dir() and d.name.startswith("checkpoint-")]

            if not manifest_file.exists() and not checkpoints:
                # Corrupted empty folder from hard crash before step 1
                quarantine_dir = candidates_path / "quarantine" / candidate_folder.name
                quarantine_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(candidate_folder), str(quarantine_dir))
                quarantined.append(candidate_folder.name)
                logger.warning(f"Quarantined uninitialized candidate dir: {candidate_folder.name}")
                continue

            # If checkpoints exist, verify integrity
            has_valid_ckpt = False
            for ckpt in checkpoints:
                cfg = ckpt / "adapter_config.json"
                st = ckpt / "trainer_state.json"
                w = ckpt / "adapter_model.bin"
                if cfg.exists() and st.exists() and w.exists():
                    has_valid_ckpt = True
                    break

            if has_valid_ckpt:
                recovered.append(candidate_folder.name)
            else:
                quarantine_dir = candidates_path / "quarantine" / candidate_folder.name
                quarantine_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(candidate_folder), str(quarantine_dir))
                quarantined.append(candidate_folder.name)
                logger.warning(f"Quarantined corrupt checkpoint dir: {candidate_folder.name}")

        # Ensure champion model was never corrupted
        champ_path = Path(self.config.champion_dir)
        champion_intact = champ_path.exists()

        return {
            "recovered_candidates": recovered,
            "quarantined_candidates": quarantined,
            "champion_intact": champion_intact,
            "status": "CRASH_RECOVERY_COMPLETE",
        }

    def get_cycle_history(self) -> List[TrainingCycleResult]:
        """Return history of executed training cycles."""
        return list(self._cycle_history)
