"""Dream Reflection and Pattern Consolidator for Project NOVA.

Analyzes completed counterfactual simulations for novel patterns, unresolved questions,
and candidate explanations, synthesizing bounded candidate hypotheses with strict provenance.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Union
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from nova.dreams.simulator import HypothesisCandidate, SimulationResult, SimulationStep
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest

logger = logging.getLogger("nova.dreams.consolidator")


class ReflectionPattern(BaseModel):
    """Novel pattern or behavioral invariant identified across simulation steps."""

    model_config = ConfigDict(extra="forbid")

    pattern_id: str = Field(default_factory=lambda: f"pat-{uuid4().hex[:8]}", description="Unique pattern identifier.")
    pattern_type: str = Field(..., description="Type of pattern (e.g. INVARIANT, DIVERGENCE, ATTRACTOR, OSCILLATION).")
    description: str = Field(..., min_length=1, description="Detailed description of observed pattern.")
    significance: float = Field(default=0.5, ge=0.0, le=1.0, description="Estimated significance/novelty score.")
    supporting_step_indices: List[int] = Field(default_factory=list, description="Step indices exhibiting this pattern.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional pattern metadata.")


class CandidateExplanation(BaseModel):
    """Plausible explanation for an unresolved question or unexpected state observed during simulation."""

    model_config = ConfigDict(extra="forbid")

    explanation_id: str = Field(default_factory=lambda: f"exp-{uuid4().hex[:8]}", description="Unique explanation identifier.")
    question: str = Field(..., min_length=1, description="The unresolved question addressed.")
    explanation: str = Field(..., min_length=1, description="Synthesized candidate explanation.")
    confidence: float = Field(default=0.35, ge=0.0, le=1.0, description="Initial non-verified confidence.")
    assumptions: List[str] = Field(default_factory=list, description="Explicit assumptions underpinning explanation.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Contextual explanation metadata.")


class ConsolidatorConfig(BaseModel):
    """Configuration guardrails for dream reflection and consolidation."""

    model_config = ConfigDict(extra="forbid")

    max_hypotheses: int = Field(default=3, ge=1, le=5, description="Maximum hypotheses to synthesize (bounded between 1 and 3 by default).")
    min_pattern_significance: float = Field(default=0.3, ge=0.0, le=1.0, description="Minimum significance threshold to retain a pattern.")
    default_hypothesis_confidence: float = Field(default=0.35, ge=0.0, le=0.5, description="Initial low baseline confidence for unverified hypotheses.")
    allow_uninformative_synthesis: bool = Field(default=False, description="Whether to force hypothesis generation on uninformative runs (strictly False by default).")


class DreamReflectionReport(BaseModel):
    """Authoritative output of dream reflection analysis containing patterns, questions, and unverified hypotheses."""

    model_config = ConfigDict(extra="forbid")

    dream_id: str = Field(..., description="Origin dream ID.")
    scenario_title: str = Field(..., description="Title of analyzed simulation scenario.")
    patterns: List[ReflectionPattern] = Field(default_factory=list, description="Discovered novel patterns.")
    unresolved_questions: List[str] = Field(default_factory=list, description="Unresolved questions from simulation.")
    candidate_explanations: List[CandidateExplanation] = Field(default_factory=list, description="Candidate explanations.")
    hypotheses: List[HypothesisCandidate] = Field(default_factory=list, description="Formulated candidate hypotheses.")
    has_actionable_hypotheses: bool = Field(default=False, description="True if one or more valid hypotheses were synthesized.")
    reflection_summary: str = Field(..., description="High-level narrative summary of reflection findings.")
    tokens_used: int = Field(default=0, ge=0, description="Tokens consumed during reflection analysis.")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp of reflection report formulation.",
    )

    @field_validator("hypotheses")
    @classmethod
    def validate_hypotheses_provenance(cls, v: List[HypothesisCandidate]) -> List[HypothesisCandidate]:
        for h in v:
            if h.status.upper() in ("VERIFIED", "FACT", "VERIFIED_FACT"):
                raise ValueError(f"Dream hypotheses must be unverified with status='HYPOTHESIS', got '{h.status}'")
            if not h.dream_id:
                raise ValueError("HypothesisCandidate must retain a non-empty dream_id for provenance.")
        return v


class DreamReflectionConsolidator:
    """Consolidates simulation findings into structured patterns, unresolved questions, and low-confidence candidate hypotheses."""

    def __init__(
        self,
        provider: Optional[ModelProvider] = None,
        config: Optional[ConsolidatorConfig] = None,
    ) -> None:
        """Initialize the Dream Reflection Consolidator.

        Args:
            provider: Optional LLM model provider for cognitive reflection synthesis.
            config: Configuration and bounds for reflection output.
        """
        self.provider = provider
        self.config = config or ConsolidatorConfig()

    async def reflect_on_simulation(
        self,
        simulation: SimulationResult,
        parent_memory_refs: Optional[Sequence[str]] = None,
        config_override: Optional[ConsolidatorConfig] = None,
    ) -> DreamReflectionReport:
        """Analyze a completed simulation result and generate a comprehensive reflection report.

        Args:
            simulation: Completed SimulationResult object.
            parent_memory_refs: Optional parent memory IDs inherited by the simulation.
            config_override: Optional config overriding instance defaults.

        Returns:
            DreamReflectionReport with discovered patterns, questions, candidate explanations, and hypotheses.
        """
        cfg = config_override or self.config
        inherited_refs = list(parent_memory_refs or [])

        # Step 1: Evaluate simulation utility / informativeness
        is_informative = self._is_simulation_informative(simulation)
        if not is_informative and not cfg.allow_uninformative_synthesis:
            logger.info("Simulation %s deemed uninformative. Bypassing hypothesis forcing.", simulation.dream_id)
            return DreamReflectionReport(
                dream_id=simulation.dream_id,
                scenario_title=simulation.scenario_title,
                patterns=[],
                unresolved_questions=["Simulation produced negligible state mutation or trivial steps."],
                candidate_explanations=[],
                hypotheses=[],
                has_actionable_hypotheses=False,
                reflection_summary=f"Simulation '{simulation.scenario_title}' completed with 0 novel patterns; no hypotheses generated.",
                tokens_used=0,
            )

        # Step 2: Extract patterns, questions, and explanations
        if self.provider is not None:
            report = await self._reflect_with_provider(simulation, inherited_refs, cfg)
        else:
            report = self._reflect_deterministic(simulation, inherited_refs, cfg)

        return report

    def _is_simulation_informative(self, simulation: SimulationResult) -> bool:
        """Determine whether simulation produced sufficient novelty to warrant hypothesis synthesis."""
        if not simulation.steps:
            return False
        
        # Check if all step actions or observations are empty
        has_content = any(len(s.hypothetical_observation.strip()) > 5 for s in simulation.steps)
        if not has_content:
            return False

        # Check if final state or state deltas mutated anything
        has_state_delta = bool(simulation.final_state) or any(bool(s.state_delta) for s in simulation.steps)
        has_insights = bool(simulation.insights)

        return has_state_delta or has_insights

    async def _reflect_with_provider(
        self,
        simulation: SimulationResult,
        parent_memory_refs: List[str],
        cfg: ConsolidatorConfig,
    ) -> DreamReflectionReport:
        """Use LLM provider to synthesize rich reflection analysis with fallback."""
        try:
            steps_desc = "\n".join(
                f"- Step {s.step_index}: Action: '{s.action}' -> Result: '{s.hypothetical_observation}' (State delta: {s.state_delta})"
                for s in simulation.steps
            )
            prompt = (
                f"You are the Dream Reflection Consolidator for NOVA.\n"
                f"Analyze the following counterfactual dream simulation:\n"
                f"Scenario: {simulation.scenario_title} (Dream ID: {simulation.dream_id})\n"
                f"Final Sandbox State: {simulation.final_state}\n"
                f"Simulation Steps:\n{steps_desc}\n\n"
                f"Instructions:\n"
                f"1. Identify up to 2 novel patterns/invariants observed.\n"
                f"2. Formulate 1-2 unresolved questions raised by the simulation.\n"
                f"3. Provide candidate explanations for the questions.\n"
                f"4. Propose up to {cfg.max_hypotheses} candidate hypotheses (low-confidence, requiring verification).\n"
                f"Output your reflection concisely."
            )
            req = GenerationRequest(
                prompt=prompt,
                max_tokens=800,
                temperature=0.6,
            )
            assert self.provider is not None
            res = await self.provider.generate(req)
            tokens_used = res.usage.total_tokens if res.usage else len(res.text) // 4

            # Formulate structured output from response text & simulation context
            return self._build_report_from_synthesis(
                simulation=simulation,
                parent_memory_refs=parent_memory_refs,
                cfg=cfg,
                summary_text=res.text.strip(),
                tokens_used=tokens_used,
            )
        except Exception as e:
            logger.warning("Provider reflection failed: %s. Falling back to deterministic reflection.", e)
            return self._reflect_deterministic(simulation, parent_memory_refs, cfg)

    def _reflect_deterministic(
        self,
        simulation: SimulationResult,
        parent_memory_refs: List[str],
        cfg: ConsolidatorConfig,
    ) -> DreamReflectionReport:
        """Deterministically extract patterns, questions, explanations, and hypotheses from simulation steps."""
        patterns: List[ReflectionPattern] = []
        unresolved_questions: List[str] = []
        candidate_explanations: List[CandidateExplanation] = []
        hypotheses: List[HypothesisCandidate] = []

        # Analyze steps for state transitions and anomalies
        mutated_keys = list(simulation.final_state.keys())
        step_count = len(simulation.steps)

        # Pattern 1: State Dynamics
        if mutated_keys:
            patterns.append(
                ReflectionPattern(
                    pattern_type="STATE_MUTATION",
                    description=f"Simulation manifested perturbations across state variables: {mutated_keys[:4]} across {step_count} steps.",
                    significance=0.65,
                    supporting_step_indices=list(range(step_count)),
                    metadata={"mutated_keys": mutated_keys},
                )
            )

        # Pattern 2: Behavioral Stability or Divergence
        if simulation.terminated_early:
            patterns.append(
                ReflectionPattern(
                    pattern_type="BOUNDARY_LIMIT",
                    description=f"Simulation reached boundary constraint: {simulation.termination_reason or 'execution limit'}.",
                    significance=0.50,
                    supporting_step_indices=[max(0, step_count - 1)],
                )
            )
        else:
            patterns.append(
                ReflectionPattern(
                    pattern_type="COUNTERFACTUAL_CONVERGENCE",
                    description=f"Premise in '{simulation.scenario_title}' maintained sandbox consistency over {step_count} step(s).",
                    significance=0.60,
                    supporting_step_indices=list(range(step_count)),
                )
            )

        # Formulate unresolved question
        target_var = mutated_keys[0] if mutated_keys else "system_equilibrium"
        q1 = f"Under what boundary conditions does '{target_var}' stabilize when counterfactual assumptions hold?"
        unresolved_questions.append(q1)

        # Candidate explanation
        exp1 = CandidateExplanation(
            question=q1,
            explanation=f"State perturbation in '{target_var}' appears bounded by simulated subsystem constraints rather than divergent runaway.",
            confidence=cfg.default_hypothesis_confidence,
            assumptions=[f"Counterfactual conditions in {simulation.scenario_title} reflect plausible domain dynamics."],
        )
        candidate_explanations.append(exp1)

        # Synthesize 1–3 Hypotheses
        num_hypotheses = min(cfg.max_hypotheses, max(1, len(simulation.insights) or 1))
        for i in range(num_hypotheses):
            if i == 0:
                stmt = f"Hypothesis: In counterfactual scenarios like '{simulation.scenario_title}', state perturbation on {target_var} maintains localized sandbox stability."
            elif i == 1:
                stmt = f"Hypothesis: Step progression in '{simulation.scenario_title}' suggests emergent dependency between {mutated_keys[:2]} and counterfactual premises."
            else:
                stmt = f"Hypothesis: Explanatory dynamics in '{simulation.scenario_title}' predict observable variance under targeted boundary conditions."

            h = HypothesisCandidate(
                dream_id=simulation.dream_id,
                statement=stmt,
                source_type="simulation",
                status="HYPOTHESIS",
                parent_memory_refs=parent_memory_refs,
                confidence=cfg.default_hypothesis_confidence,
                requires_verification=True,
            )
            hypotheses.append(h)

        summary = (
            f"Consolidated reflection on '{simulation.scenario_title}': identified {len(patterns)} patterns, "
            f"{len(unresolved_questions)} unresolved questions, and formulated {len(hypotheses)} candidate hypotheses for verification routing."
        )

        return DreamReflectionReport(
            dream_id=simulation.dream_id,
            scenario_title=simulation.scenario_title,
            patterns=patterns,
            unresolved_questions=unresolved_questions,
            candidate_explanations=candidate_explanations,
            hypotheses=hypotheses,
            has_actionable_hypotheses=len(hypotheses) > 0,
            reflection_summary=summary,
            tokens_used=120,
        )

    def _build_report_from_synthesis(
        self,
        simulation: SimulationResult,
        parent_memory_refs: List[str],
        cfg: ConsolidatorConfig,
        summary_text: str,
        tokens_used: int,
    ) -> DreamReflectionReport:
        """Parse or package provider synthesis text into a structured DreamReflectionReport."""
        # Derive primary pattern from synthesis
        pattern = ReflectionPattern(
            pattern_type="SYNTHESIZED_INSIGHT",
            description=summary_text[:200] if len(summary_text) > 200 else summary_text,
            significance=0.70,
            supporting_step_indices=list(range(len(simulation.steps))),
        )

        q1 = f"What empirical evidence validates the simulated dynamics in '{simulation.scenario_title}'?"
        exp1 = CandidateExplanation(
            question=q1,
            explanation=summary_text[:300],
            confidence=cfg.default_hypothesis_confidence,
            assumptions=["Simulation observations remain unverified until corroborating evidence is secured."],
        )

        # Create candidate hypotheses bounded by max_hypotheses
        hypotheses: List[HypothesisCandidate] = []
        stmt = f"Hypothesis: Simulated premise '{simulation.scenario_title}' yields candidate outcome: {summary_text[:160].strip()}."
        h1 = HypothesisCandidate(
            dream_id=simulation.dream_id,
            statement=stmt,
            source_type="simulation",
            status="HYPOTHESIS",
            parent_memory_refs=parent_memory_refs,
            confidence=cfg.default_hypothesis_confidence,
            requires_verification=True,
        )
        hypotheses.append(h1)

        return DreamReflectionReport(
            dream_id=simulation.dream_id,
            scenario_title=simulation.scenario_title,
            patterns=[pattern],
            unresolved_questions=[q1],
            candidate_explanations=[exp1],
            hypotheses=hypotheses,
            has_actionable_hypotheses=True,
            reflection_summary=summary_text[:400],
            tokens_used=tokens_used,
        )
