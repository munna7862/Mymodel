"""Bounded Counterfactual Simulator with Sandbox Isolation and Hypothesis Extraction."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Union
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from nova.dreams.generator import DreamScenario
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest

logger = logging.getLogger("nova.dreams.simulator")


class SimulationStep(BaseModel):
    """Single step in a bounded counterfactual simulation run."""

    model_config = ConfigDict(extra="forbid")

    step_index: int = Field(..., ge=0, description="0-indexed step counter.")
    action: str = Field(..., min_length=1, description="Simulated action or perturbation.")
    hypothetical_observation: str = Field(..., min_length=1, description="Simulated consequence or outcome.")
    state_delta: Dict[str, Any] = Field(default_factory=dict, description="Variables altered in this step.")
    tokens_used: int = Field(default=0, ge=0, description="Tokens used for this step simulation.")


class HypothesisCandidate(BaseModel):
    """Structured hypothesis derived from dream simulation reflection, routed for verification."""

    model_config = ConfigDict(extra="forbid")

    hypothesis_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique identifier.")
    dream_id: str = Field(..., description="Lineage ID of origin dream scenario.")
    statement: str = Field(..., min_length=1, description="Synthesized hypothetical claim.")
    source_type: str = Field(default="simulation", description="Provenance source type.")
    status: str = Field(default="HYPOTHESIS", description="Lifecycle state. Must be HYPOTHESIS.")
    parent_memory_refs: List[str] = Field(default_factory=list, description="IDs of parent memories providing context.")
    confidence: float = Field(default=0.35, ge=0.0, le=1.0, description="Initial non-verified confidence.")
    requires_verification: bool = Field(default=True, description="Flag mandating Phase 3/6 verification before persistence.")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp of hypothesis formulation.",
    )

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v.upper() in ("VERIFIED", "FACT", "VERIFIED_FACT"):
            raise ValueError(f"HypothesisCandidate cannot have status='{v}'. Dream outputs must be HYPOTHESIS.")
        return v


class SimulationConfig(BaseModel):
    """Configuration and guardrails for bounded simulation runs."""

    model_config = ConfigDict(extra="forbid")

    max_steps: int = Field(default=5, ge=1, le=20, description="Maximum simulation steps before termination.")
    max_tokens: int = Field(default=3000, ge=100, le=3000, description="Cumulative token budget ceiling.")
    timeout_seconds: float = Field(default=10.0, ge=0.00001, le=60.0, description="Maximum wall-clock execution time.")


class SimulationResult(BaseModel):
    """Authoritative result of a bounded counterfactual simulation."""

    model_config = ConfigDict(extra="forbid")

    dream_id: str = Field(..., description="ID of associated dream scenario.")
    scenario_title: str = Field(..., description="Title of simulated scenario.")
    is_simulation: bool = Field(default=True, description="Simulation flag; always True.")
    status: str = Field(default="SIMULATION", description="Status; always SIMULATION.")
    steps: List[SimulationStep] = Field(default_factory=list, description="Sequence of executed simulation steps.")
    final_state: Dict[str, Any] = Field(default_factory=dict, description="Final simulated sandbox state.")
    insights: List[str] = Field(default_factory=list, description="Extracted insights and observations.")
    hypotheses: List[HypothesisCandidate] = Field(default_factory=list, description="Generated candidate hypotheses.")
    total_tokens: int = Field(default=0, ge=0, description="Total tokens consumed across all steps.")
    execution_time_ms: float = Field(default=0.0, ge=0.0, description="Execution elapsed time in milliseconds.")
    terminated_early: bool = Field(default=False, description="Whether simulation terminated due to budget/timeout.")
    termination_reason: Optional[str] = Field(default=None, description="Reason for early termination if applicable.")

    @field_validator("is_simulation")
    @classmethod
    def validate_is_simulation(cls, v: bool) -> bool:
        if not v:
            raise ValueError("SimulationResult must have is_simulation=True.")
        return True

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v.upper() in ("VERIFIED", "FACT", "VERIFIED_FACT"):
            raise ValueError(f"SimulationResult cannot have status='{v}'.")
        return v


class BoundedSimulator:
    """Executes counterfactual simulation sandboxes within strict step, token, and time bounds."""

    def __init__(
        self,
        provider: Optional[ModelProvider] = None,
        config: Optional[SimulationConfig] = None,
    ) -> None:
        """Initialize Bounded Simulator.

        Args:
            provider: Optional LLM model provider for simulation step generation.
            config: Default simulation configuration and guardrails.
        """
        self.provider = provider
        self.config = config or SimulationConfig()

    async def run_simulation(
        self,
        scenario: DreamScenario,
        initial_state: Optional[Dict[str, Any]] = None,
        config_override: Optional[SimulationConfig] = None,
    ) -> SimulationResult:
        """Execute a step-bounded simulation run for the given scenario.

        Args:
            scenario: DreamScenario to simulate.
            initial_state: Optional initial sandbox variables.
            config_override: Optional override for step/token bounds.

        Returns:
            SimulationResult containing steps, insights, and candidate hypotheses.
        """
        active_config = config_override or self.config
        start_time = time.perf_counter()

        current_state: Dict[str, Any] = dict(initial_state or {})
        steps: List[SimulationStep] = []
        total_tokens = 0
        terminated_early = False
        termination_reason: Optional[str] = None

        for step_idx in range(active_config.max_steps):
            # Check timeout limit
            elapsed = time.perf_counter() - start_time
            if elapsed >= active_config.timeout_seconds:
                terminated_early = True
                termination_reason = f"Timeout limit reached ({active_config.timeout_seconds}s)"
                break

            # Check token limit
            if total_tokens >= active_config.max_tokens:
                terminated_early = True
                termination_reason = f"Token budget exceeded ({active_config.max_tokens} tokens)"
                break

            # Execute step
            step_action = f"Step {step_idx + 1}: Perturbing '{scenario.premise[:50]}' in state: {list(current_state.keys())}"
            step_obs, delta, step_tokens = await self._execute_step(
                scenario=scenario,
                step_idx=step_idx,
                current_state=current_state,
                remaining_tokens=max(50, active_config.max_tokens - total_tokens),
            )

            total_tokens += step_tokens
            current_state.update(delta)

            steps.append(
                SimulationStep(
                    step_index=step_idx,
                    action=step_action,
                    hypothetical_observation=step_obs,
                    state_delta=delta,
                    tokens_used=step_tokens,
                )
            )

        # Reflection and hypothesis extraction
        insights, hypotheses = self._reflect_and_extract_hypotheses(scenario, steps, current_state)

        elapsed_ms = (time.perf_counter() - start_time) * 1000.0

        return SimulationResult(
            dream_id=scenario.dream_id,
            scenario_title=scenario.title,
            is_simulation=True,
            status="SIMULATION",
            steps=steps,
            final_state=current_state,
            insights=insights,
            hypotheses=hypotheses,
            total_tokens=total_tokens,
            execution_time_ms=round(elapsed_ms, 2),
            terminated_early=terminated_early,
            termination_reason=termination_reason,
        )

    async def _execute_step(
        self,
        scenario: DreamScenario,
        step_idx: int,
        current_state: Dict[str, Any],
        remaining_tokens: int,
    ) -> tuple[str, Dict[str, Any], int]:
        """Execute a single simulation step."""
        if self.provider is not None:
            try:
                prompt = (
                    f"Simulate step {step_idx + 1} for counterfactual scenario:\n"
                    f"Premise: {scenario.premise}\n"
                    f"Current Sandbox State: {current_state}\n\n"
                    f"Describe the immediate hypothetical consequence and state mutation."
                )
                req = GenerationRequest(
                    prompt=prompt,
                    max_tokens=min(remaining_tokens, 500),
                    temperature=0.7,
                )
                res = await self.provider.generate(req)
                tokens = res.usage.total_tokens if res.usage else min(len(res.text) // 4, remaining_tokens)
                delta = {f"var_step_{step_idx + 1}": f"mutated_val_{step_idx + 1}"}
                return res.text.strip(), delta, tokens
            except Exception as e:
                logger.warning("Provider error in BoundedSimulator._execute_step: %s. Using fallback.", e)

        # Deterministic simulation step
        obs = f"In step {step_idx + 1}, premise '{scenario.premise[:35]}' causes hypothetical perturbation in subsystem {step_idx + 1}."
        delta = {f"variable_step_{step_idx + 1}": f"observed_effect_{step_idx + 1}"}
        tokens = min(75, remaining_tokens)
        return obs, delta, tokens

    def _reflect_and_extract_hypotheses(
        self,
        scenario: DreamScenario,
        steps: List[SimulationStep],
        final_state: Dict[str, Any],
    ) -> tuple[List[str], List[HypothesisCandidate]]:
        """Synthesize insights and produce candidate hypotheses (strictly unverified)."""
        insights: List[str] = [
            f"Under counterfactual premise '{scenario.premise[:60]}', system demonstrated stability across {len(steps)} simulated steps.",
            f"Exploration goal addressed: {scenario.exploration_goals[0] if scenario.exploration_goals else 'boundary dynamics'}",
        ]

        # Extract structured hypothesis candidate
        statement = f"Hypothesis: If {scenario.premise}, then system behavior shifts according to observed simulation state ({list(final_state.keys())})."
        hypothesis = HypothesisCandidate(
            dream_id=scenario.dream_id,
            statement=statement,
            source_type="simulation",
            status="HYPOTHESIS",
            parent_memory_refs=scenario.parent_memory_refs,
            confidence=0.35,
            requires_verification=True,
        )

        return insights, [hypothesis]
