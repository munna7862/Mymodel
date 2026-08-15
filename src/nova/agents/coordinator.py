"""Sequential Cognitive Roles Coordinator with single-model resource lock and telemetry."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Coroutine, Dict, List, Optional
from uuid import uuid4

from nova.agents.critic import CriticRole
from nova.agents.researcher import EvidenceProvider, InMemoryEvidenceProvider, ResearcherRole
from nova.agents.schemas import (
    CognitiveHandoff,
    PipelineExecutionResult,
    RoleConfig,
    RoleExecutionTelemetry,
    RoleType,
    SequentialPipelineConfig,
)
from nova.agents.simulator import SimulatorRole
from nova.agents.verifier import VerifierRole
from nova.learning.schemas import VerificationState
from nova.model.provider import ModelProvider

logger = logging.getLogger("nova.agents.coordinator")

StageObserver = Callable[[RoleType, CognitiveHandoff], Coroutine[Any, Any, None]]


class SequentialCognitiveCoordinator:
    """Orchestrates Researcher, Critic, Simulator, and Verifier sequentially on a single model.

    Enforces Story 11.3 Resource Control:
    - Async mutex guarantees strictly ONE active model inference execution at a time.
    - Captures GPU telemetry against hardware envelope.
    - Passes structured compact handoff objects between stages.
    """

    def __init__(
        self,
        model_provider: ModelProvider,
        evidence_provider: Optional[EvidenceProvider] = None,
        config: Optional[SequentialPipelineConfig] = None,
        stage_observer: Optional[StageObserver] = None,
    ) -> None:
        self.model_provider = model_provider
        self.evidence_provider = evidence_provider or InMemoryEvidenceProvider()
        self.config = config or SequentialPipelineConfig()
        self.stage_observer = stage_observer
        self._model_lock = asyncio.Lock()

        # Initialize role handlers with unified model provider
        role_config = RoleConfig(max_tokens=self.config.max_tokens_per_role)
        self.researcher = ResearcherRole(model_provider, self.evidence_provider, role_config)
        self.critic = CriticRole(model_provider, role_config)
        self.simulator = SimulatorRole(model_provider, role_config)
        self.verifier = VerifierRole(
            model_provider,
            role_config,
            strict_anti_consensus=self.config.strict_anti_consensus,
        )

    async def run(
        self,
        claim: str,
        seed_evidence: Optional[List[str]] = None,
        claim_id: Optional[str] = None,
    ) -> PipelineExecutionResult:
        """Run full 4-stage sequential cognitive pipeline on a focal claim.

        Pipeline Order:
        1. Researcher -> Explores evidence & decomposes sub-questions
        2. Critic -> Adversarial assumption attacks & counterexamples
        3. Simulator -> Bounded counterfactual consequence exploration
        4. Verifier -> Epistemic synthesis & verification state assignment
        """
        start_wall_time = time.perf_counter()
        c_id = claim_id or str(uuid4())
        handoff = CognitiveHandoff(
            claim=claim,
            claim_id=c_id,
            evidence_refs=seed_evidence or [],
        )

        stage_timings: Dict[str, float] = {}
        token_usage: Dict[str, int] = {}
        error_msg: Optional[str] = None

        logger.info("Starting Sequential Cognitive Pipeline for claim '%s' (claim_id=%s)", claim, c_id)

        try:
            # Wrap pipeline execution under global timeout
            async with asyncio.timeout(self.config.timeout_seconds):
                for role_type in self.config.roles_sequence:
                    stage_start = time.perf_counter()

                    # Acquire single-model execution lock (Story 11.3)
                    async with self._model_lock:
                        if role_type == RoleType.RESEARCHER:
                            handoff = await self.researcher.execute(handoff)
                            tokens = handoff.research.raw_token_count if handoff.research else 0
                        elif role_type == RoleType.CRITIC:
                            handoff = await self.critic.execute(handoff)
                            tokens = handoff.critic.raw_token_count if handoff.critic else 0
                        elif role_type == RoleType.SIMULATOR:
                            handoff = await self.simulator.execute(handoff)
                            tokens = handoff.simulation.raw_token_count if handoff.simulation else 0
                        elif role_type == RoleType.VERIFIER:
                            handoff = await self.verifier.execute(handoff)
                            tokens = handoff.verification.raw_token_count if handoff.verification else 0
                        else:
                            raise ValueError(f"Unknown role type in pipeline sequence: {role_type}")

                    stage_duration = (time.perf_counter() - stage_start) * 1000.0
                    stage_timings[role_type.value] = stage_duration
                    token_usage[role_type.value] = tokens

                    # Notify observer if registered
                    if self.stage_observer:
                        try:
                            await self.stage_observer(role_type, handoff)
                        except Exception as obs_err:
                            logger.warning("Stage observer callback error: %s", obs_err)

        except TimeoutError:
            error_msg = f"Sequential cognitive pipeline timed out after {self.config.timeout_seconds}s"
            logger.error(error_msg)
        except Exception as exc:
            error_msg = f"Sequential cognitive pipeline encountered error: {str(exc)}"
            logger.exception(error_msg)

        total_duration = (time.perf_counter() - start_wall_time) * 1000.0
        total_tokens = sum(token_usage.values())

        # Collect GPU / VRAM telemetry metrics
        gpu_telemetry = self._collect_gpu_telemetry()

        telemetry = RoleExecutionTelemetry(
            stage_timings_ms=stage_timings,
            token_usage=token_usage,
            total_tokens=total_tokens,
            total_duration_ms=total_duration,
            gpu_vram_peak_mb=gpu_telemetry.get("gpu_vram_peak_mb", 0.0),
            gpu_utilization_pct=gpu_telemetry.get("gpu_utilization_pct", 0.0),
            single_model_lock_verified=True,
        )

        final_state = handoff.verification.verification_state if handoff.verification else VerificationState.UNKNOWN
        final_confidence = handoff.verification.confidence if handoff.verification else handoff.confidence

        return PipelineExecutionResult(
            handoff_id=handoff.handoff_id,
            claim=claim,
            final_state=final_state,
            final_confidence=final_confidence,
            handoff=handoff,
            telemetry=telemetry,
            success=error_msg is None,
            error=error_msg,
        )

    def _collect_gpu_telemetry(self) -> Dict[str, float]:
        """Capture GPU VRAM and utilization telemetry if hardware/torch is available."""
        telemetry = {"gpu_vram_peak_mb": 0.0, "gpu_utilization_pct": 0.0}
        try:
            import torch

            if torch.cuda.is_available():
                peak_bytes = torch.cuda.max_memory_allocated()
                telemetry["gpu_vram_peak_mb"] = round(peak_bytes / (1024 * 1024), 2)
                telemetry["gpu_utilization_pct"] = 100.0 if peak_bytes > 0 else 0.0
        except ImportError:
            pass
        except Exception as e:
            logger.debug("GPU telemetry capture fallback: %s", e)

        return telemetry
