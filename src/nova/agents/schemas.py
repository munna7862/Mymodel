"""Authoritative Pydantic schemas and data contracts for Sequential Multi-Agent Cognitive Roles."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from nova.learning.schemas import VerificationState


class RoleType(str, Enum):
    """Cognitive agent role classifications for sequential execution."""

    RESEARCHER = "researcher"
    CRITIC = "critic"
    SIMULATOR = "simulator"
    VERIFIER = "verifier"


class EvidenceItem(BaseModel):
    """Structured evidence item retrieved or provided for cognitive analysis."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique ID of evidence item.")
    content: str = Field(..., min_length=1, description="Textual body or snippet of the evidence.")
    source: str = Field(default="internal_memory", description="Source provider or origin of evidence.")
    confidence: float = Field(default=0.8, ge=0.0, le=1.0, description="Inherent credibility score.")
    relevance_score: float = Field(default=1.0, ge=0.0, le=1.0, description="Relevance score to query.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary metadata annotations.")


class ResearchOutput(BaseModel):
    """Output contract produced by Researcher role."""

    model_config = ConfigDict(extra="forbid")

    claim: str = Field(..., min_length=1, description="Original claim or premise investigated.")
    sub_questions: List[str] = Field(default_factory=list, description="Decomposed investigative sub-questions.")
    evidence_items: List[EvidenceItem] = Field(default_factory=list, description="Retrieved or identified evidence items.")
    unresolved_questions: List[str] = Field(default_factory=list, description="Remaining open questions.")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="Initial evidentiary confidence.")
    summary: str = Field(..., min_length=1, description="Concise synthesis of research findings.")
    raw_token_count: int = Field(default=0, ge=0, description="Tokens consumed during research generation.")


class AssumptionAttack(BaseModel):
    """Structured attack on a specific claim assumption by Critic role."""

    model_config = ConfigDict(extra="forbid")

    assumption: str = Field(..., min_length=1, description="The explicit or implicit premise challenged.")
    counterexample: Optional[str] = Field(default=None, description="Concrete counterexample or edge case.")
    severity: float = Field(default=0.5, ge=0.0, le=1.0, description="Vulnerability severity score.")
    reasoning: str = Field(..., min_length=1, description="Dialectical critique justification.")


class CriticOutput(BaseModel):
    """Output contract produced by Critic role."""

    model_config = ConfigDict(extra="forbid")

    claim: str = Field(..., min_length=1, description="Original claim evaluated.")
    assumptions_challenged: List[AssumptionAttack] = Field(default_factory=list, description="Detailed assumption attacks.")
    counterexamples: List[str] = Field(default_factory=list, description="Key counterexamples discovered.")
    vulnerability_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Overall vulnerability score (0.0=solid, 1.0=critically flawed).")
    critic_notes: List[str] = Field(default_factory=list, description="Concise bullet points summarizing critique.")
    alternative_hypotheses: List[str] = Field(default_factory=list, description="Plausible alternative explanations.")
    is_robust: bool = Field(default=True, description="Whether claim held up against critical scrutiny.")
    raw_token_count: int = Field(default=0, ge=0, description="Tokens consumed during critique generation.")


class SimulationStep(BaseModel):
    """Step in a counterfactual scenario exploration."""

    model_config = ConfigDict(extra="forbid")

    step_index: int = Field(..., ge=0, description="Sequential step index.")
    action_or_event: str = Field(..., min_length=1, description="Action, condition, or perturbation.")
    state_delta: str = Field(..., min_length=1, description="State transformation resulting from event.")
    observed_consequence: str = Field(..., min_length=1, description="Consequence on claim validity.")


class SimulationBranch(BaseModel):
    """Branch exploring a specific counterfactual premise."""

    model_config = ConfigDict(extra="forbid")

    branch_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique ID for branch.")
    counterfactual_premise: str = Field(..., min_length=1, description="Counterfactual 'what-if' premise.")
    steps: List[SimulationStep] = Field(default_factory=list, description="Step progression.")
    outcome: str = Field(..., min_length=1, description="Final outcome or end-state.")
    divergence_score: float = Field(default=0.5, ge=0.0, le=1.0, description="Degree of deviation from baseline.")
    plausibility: float = Field(default=0.5, ge=0.0, le=1.0, description="Plausibility of counterfactual branch.")


class SimulationOutput(BaseModel):
    """Output contract produced by Simulator role."""

    model_config = ConfigDict(extra="forbid")

    claim: str = Field(..., min_length=1, description="Original claim under simulation.")
    counterfactual_premise: str = Field(..., min_length=1, description="Primary counterfactual hypothesis tested.")
    branches: List[SimulationBranch] = Field(default_factory=list, description="Explored counterfactual branches.")
    key_vulnerabilities_exposed: List[str] = Field(default_factory=list, description="Edge failure modes exposed.")
    overall_divergence: float = Field(default=0.0, ge=0.0, le=1.0, description="Overall divergence metric.")
    summary: str = Field(..., min_length=1, description="Concise simulation conclusions.")
    raw_token_count: int = Field(default=0, ge=0, description="Tokens consumed during simulation.")


class VerificationOutput(BaseModel):
    """Output contract produced by Verifier role."""

    model_config = ConfigDict(extra="forbid")

    claim: str = Field(..., min_length=1, description="Original claim verified.")
    verification_state: VerificationState = Field(..., description="Authoritative categorical verification state.")
    corroboration_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Objective evidence corroboration score.")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="Calibrated subjective confidence.")
    evidence_refs: List[str] = Field(default_factory=list, description="Corroborating evidence citations or IDs.")
    critic_rebuttals: List[str] = Field(default_factory=list, description="Rebuttals or mitigations against critic notes.")
    simulation_findings: List[str] = Field(default_factory=list, description="Key empirical simulation findings incorporated.")
    synthesis_summary: str = Field(..., min_length=1, description="Holistic epistemic synthesis explanation.")
    unresolved_issues: List[str] = Field(default_factory=list, description="Remaining unresolved caveats or uncertainties.")
    raw_token_count: int = Field(default=0, ge=0, description="Tokens consumed during verification.")


class CognitiveHandoff(BaseModel):
    """Structured compact handoff payload exchanged between sequential roles.

    Story 11.2: Do not pass entire raw role outputs or prompt transcripts.
    Uses compact objects containing: claim, evidence_refs, critic_notes,
    alternatives, simulation_results, confidence.
    """

    model_config = ConfigDict(extra="forbid")

    handoff_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique UUID for handoff state.")
    claim_id: str = Field(default_factory=lambda: str(uuid4()), description="Stable claim lineage UUID.")
    claim: str = Field(..., min_length=1, description="The focal claim or inquiry being processed.")
    current_stage: RoleType = Field(default=RoleType.RESEARCHER, description="Current active or next stage.")
    
    # Structured role outputs (compact representation)
    research: Optional[ResearchOutput] = Field(default=None, description="Research findings payload.")
    critic: Optional[CriticOutput] = Field(default=None, description="Critique findings payload.")
    simulation: Optional[SimulationOutput] = Field(default=None, description="Simulation findings payload.")
    verification: Optional[VerificationOutput] = Field(default=None, description="Verification findings payload.")

    # Story 11.2 compact properties
    evidence_refs: List[str] = Field(default_factory=list, description="Evidence reference IDs or citations.")
    critic_notes: List[str] = Field(default_factory=list, description="Key objections and criticisms.")
    alternatives: List[str] = Field(default_factory=list, description="Alternative hypotheses identified.")
    simulation_results: List[str] = Field(default_factory=list, description="Key simulation branch outcomes.")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="Cumulative confidence assessment.")

    # Metadata & Tracking
    compact_summary: str = Field(default="", description="High-density text summary of current cumulative context.")
    stage_history: List[str] = Field(default_factory=list, description="Sequence of completed role stages.")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp of handoff creation.",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp of last update.",
    )

    def compact_context_prompt(self, target_role: RoleType) -> str:
        """Render a strictly bounded, compact contextual summary for target role.

        Prevents quadratic context token bloating while preserving all essential epistemic signals.
        """
        lines = [
            f"Focal Claim: {self.claim}",
            f"Current Cumulative Confidence: {self.confidence:.2f}",
        ]
        if self.evidence_refs:
            lines.append(f"Evidence Citations ({len(self.evidence_refs)}): " + "; ".join(self.evidence_refs[:5]))
        if self.critic_notes:
            lines.append(f"Critic Objections ({len(self.critic_notes)}): " + "; ".join(self.critic_notes[:4]))
        if self.alternatives:
            lines.append(f"Alternative Hypotheses ({len(self.alternatives)}): " + "; ".join(self.alternatives[:3]))
        if self.simulation_results:
            lines.append(f"Simulation Findings ({len(self.simulation_results)}): " + "; ".join(self.simulation_results[:3]))
        if self.compact_summary:
            lines.append(f"Prior Stage Summary: {self.compact_summary}")

        lines.append(f"Target Role Assignment: {target_role.value.upper()}")
        return "\n".join(lines)


class RoleConfig(BaseModel):
    """Configuration options for individual cognitive role execution."""

    model_config = ConfigDict(extra="forbid")

    max_tokens: int = Field(default=1500, ge=100, le=4096, description="Token ceiling per role inference.")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="Sampling temperature.")
    timeout_seconds: float = Field(default=30.0, ge=1.0, le=300.0, description="Stage timeout in seconds.")
    system_prompt_override: Optional[str] = Field(default=None, description="Custom system prompt override.")


class SequentialPipelineConfig(BaseModel):
    """Configuration for end-to-end sequential cognitive roles coordinator."""

    model_config = ConfigDict(extra="forbid")

    roles_sequence: List[RoleType] = Field(
        default_factory=lambda: [
            RoleType.RESEARCHER,
            RoleType.CRITIC,
            RoleType.SIMULATOR,
            RoleType.VERIFIER,
        ],
        description="Sequential order of role executions.",
    )
    max_tokens_per_role: int = Field(default=1500, ge=100, le=4096, description="Max tokens per role invocation.")
    timeout_seconds: float = Field(default=120.0, ge=0.01, le=600.0, description="Total pipeline execution timeout.")
    enable_gpu_telemetry: bool = Field(default=True, description="Whether to capture GPU/VRAM telemetry metrics.")
    strict_anti_consensus: bool = Field(
        default=True,
        description="Enforce anti-consensus firewall forbidding VERIFIED without empirical evidence.",
    )


class RoleExecutionTelemetry(BaseModel):
    """Telemetry report capturing hardware metrics, timings, and single-model isolation proof."""

    model_config = ConfigDict(extra="forbid")

    stage_timings_ms: Dict[str, float] = Field(default_factory=dict, description="Execution duration per stage in ms.")
    token_usage: Dict[str, int] = Field(default_factory=dict, description="Tokens generated per stage.")
    total_tokens: int = Field(default=0, ge=0, description="Total tokens consumed across all roles.")
    total_duration_ms: float = Field(default=0.0, ge=0.0, description="Total pipeline execution time in ms.")
    gpu_vram_peak_mb: float = Field(default=0.0, ge=0.0, description="Peak VRAM allocated during execution in MB.")
    gpu_utilization_pct: float = Field(default=0.0, ge=0.0, description="Estimated GPU utilization %.")
    single_model_lock_verified: bool = Field(
        default=True,
        description="Proof that single model sequential lock was strictly held without concurrency.",
    )


class PipelineExecutionResult(BaseModel):
    """Final result container returned by SequentialCognitiveCoordinator."""

    model_config = ConfigDict(extra="forbid")

    handoff_id: str = Field(..., description="ID of completed handoff payload.")
    claim: str = Field(..., min_length=1, description="Focal claim analyzed.")
    final_state: VerificationState = Field(..., description="Authoritative final verification state.")
    final_confidence: float = Field(..., ge=0.0, le=1.0, description="Final calibrated confidence score.")
    handoff: CognitiveHandoff = Field(..., description="Full compact handoff object.")
    telemetry: RoleExecutionTelemetry = Field(..., description="Recorded hardware and execution telemetry.")
    success: bool = Field(default=True, description="Whether pipeline completed all sequential stages cleanly.")
    error: Optional[str] = Field(default=None, description="Error message if pipeline failed.")
