"""Candidate sample collection and provenance tracking for training data curation."""

from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import re
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from nova.learning.research import supported_target
from nova.memory.models import MemoryItem, MemoryItemCreate, MemoryStatus
from nova.learning.schemas import EvidenceReference, SourceType, VerificationState


class EligibleSource(str, Enum):
    """Explicitly approved training data source categories."""

    VERIFIED_CORRECTION = "VERIFIED_CORRECTION"
    CONVERSATION = "CONVERSATION"
    TOOL_TRACE = "TOOL_TRACE"
    RESEARCH_SUMMARY = "RESEARCH_SUMMARY"
    REASONING_CONCLUSION = "REASONING_CONCLUSION"
    SIMULATION_REFLECTION = "SIMULATION_REFLECTION"


class ProvenanceRecord(BaseModel):
    """Immutable provenance metadata tracing origin, actors, lineage, and transformation history."""

    model_config = ConfigDict(extra="forbid")

    provenance_id: UUID = Field(default_factory=uuid4, description="Unique identifier for the provenance record")
    source_type: EligibleSource = Field(..., description="Approved source type where the sample originated")
    source_id: str = Field(..., min_length=1, max_length=256, description="Origin session, correction, tool, or document ID")
    actor: str = Field(default="user", min_length=1, max_length=128, description="Actor initiating or authoring the content")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when origin interaction occurred",
    )
    lineage_hash: str = Field(..., description="Cryptographic SHA-256 hash of origin content and context")
    is_simulation: bool = Field(default=False, description="Whether this sample originated in a simulation or dream environment")
    simulation_label: Optional[str] = Field(default=None, description="Mandatory label when is_simulation is True")
    transformations: List[str] = Field(default_factory=list, description="Ordered list of applied transformations (e.g. CoT stripping, PII scrubbing)")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary provenance metadata")


class CandidateSample(BaseModel):
    """Standardized training candidate sample with strict provenance and verification metadata."""

    model_config = ConfigDict(extra="forbid")

    sample_id: UUID = Field(default_factory=uuid4, description="Unique identifier for the training sample")
    input_text: str = Field(..., min_length=1, max_length=100000, description="Input prompt or context")
    target_text: str = Field(..., min_length=1, max_length=100000, description="Target completion or expected response")
    domain: str = Field(default="general", min_length=1, max_length=64, description="Domain category (corrections, tools, reasoning, etc.)")
    source_type: EligibleSource = Field(..., description="Eligible origin source category")
    is_synthetic: bool = Field(default=False, description="Whether this sample was generated synthetically or via simulation")
    provenance: ProvenanceRecord = Field(..., description="Mandatory immutable provenance record")
    evidence: List[EvidenceReference] = Field(default_factory=list, description="Verifiable proof references corroborating the sample")
    verification_state: VerificationState = Field(
        default=VerificationState.UNKNOWN,
        description="Categorical verification state of the sample assertions",
    )
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="Numeric confidence score")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when candidate was created",
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional candidate attributes")

    def compute_content_hash(self) -> str:
        """Compute deterministic SHA-256 hash of sample input and target text."""
        payload = f"{self.input_text}::{self.target_text}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


class CandidateCollector:
    """Ingestion collector for candidate training data enforcing source eligibility and raw CoT stripping."""

    # Regex patterns for raw/hidden chain-of-thought blocks that must not pollute training datasets
    COT_PATTERNS = [
        re.compile(r"<thought>[\s\S]*?</thought>", re.IGNORECASE),
        re.compile(r"<cot>[\s\S]*?</cot>", re.IGNORECASE),
        re.compile(r"\[THOUGHT\][\s\S]*?\[/THOUGHT\]", re.IGNORECASE),
        re.compile(r"<scratchpad>[\s\S]*?</scratchpad>", re.IGNORECASE),
    ]

    def __init__(self) -> None:
        self._samples: List[CandidateSample] = []

    def add_sample(self, sample: CandidateSample) -> None:
        """Add a CandidateSample to the collector's buffer."""
        self._samples.append(sample)

    def list_samples(self) -> List[CandidateSample]:
        """List all candidate samples stored in the collector."""
        return list(self._samples)

    def clear(self) -> None:
        """Clear all stored candidate samples."""
        self._samples.clear()

    @classmethod
    def strip_raw_chain_of_thought(cls, text: str) -> str:
        """Strip raw unparsed chain-of-thought scratchpad blocks from text."""
        cleaned = text
        for pattern in cls.COT_PATTERNS:
            cleaned = pattern.sub("", cleaned)
        return cleaned.strip()

    @staticmethod
    def _generate_lineage_hash(source_id: str, content: str, actor: str) -> str:
        """Generate deterministic SHA-256 lineage hash."""
        raw = f"{source_id}::{actor}::{content}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def collect_verified_correction(
        self,
        user_prompt: str,
        corrected_response: str,
        source_id: str,
        actor: str = "user",
        evidence: Optional[List[EvidenceReference]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> CandidateSample:
        """Collect a verified user or supervisor correction."""
        cleaned_target = self.strip_raw_chain_of_thought(corrected_response)
        if not cleaned_target:
            raise ValueError("Corrected response is empty after stripping raw CoT.")

        lineage_hash = self._generate_lineage_hash(source_id, cleaned_target, actor)
        provenance = ProvenanceRecord(
            source_type=EligibleSource.VERIFIED_CORRECTION,
            source_id=source_id,
            actor=actor,
            lineage_hash=lineage_hash,
            is_simulation=False,
            transformations=["strip_raw_cot"] if cleaned_target != corrected_response else [],
            metadata=metadata or {},
        )

        return CandidateSample(
            input_text=user_prompt.strip(),
            target_text=cleaned_target,
            domain="corrections",
            source_type=EligibleSource.VERIFIED_CORRECTION,
            is_synthetic=False,
            provenance=provenance,
            evidence=evidence or [],
            verification_state=VerificationState.VERIFIED,
            confidence=1.0,
            metadata=metadata or {},
        )

    def collect_conversation(
        self,
        dialogue_turns: List[Dict[str, str]],
        source_id: str,
        context_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> CandidateSample:
        """Collect a high-quality multi-turn or single-turn conversation session."""
        if not dialogue_turns or len(dialogue_turns) < 2:
            raise ValueError("Conversation must contain at least a prompt and a response turn.")

        # Build prompt from previous turns and target from last turn
        prompt_parts = []
        for turn in dialogue_turns[:-1]:
            role = turn.get("role", "user")
            content = turn.get("content", "")
            prompt_parts.append(f"{role.capitalize()}: {content}")

        input_text = "\n".join(prompt_parts)
        last_turn = dialogue_turns[-1]
        target_raw = last_turn.get("content", "")
        cleaned_target = self.strip_raw_chain_of_thought(target_raw)

        if not cleaned_target:
            raise ValueError("Conversation target response is empty after stripping raw CoT.")

        lineage_hash = self._generate_lineage_hash(source_id, f"{input_text}::{cleaned_target}", "conversation")
        provenance = ProvenanceRecord(
            source_type=EligibleSource.CONVERSATION,
            source_id=source_id,
            actor="conversation_agent",
            lineage_hash=lineage_hash,
            is_simulation=False,
            transformations=["strip_raw_cot"] if cleaned_target != target_raw else [],
            metadata={"context_id": context_id, **(metadata or {})},
        )

        return CandidateSample(
            input_text=input_text.strip(),
            target_text=cleaned_target,
            domain="conversation",
            source_type=EligibleSource.CONVERSATION,
            is_synthetic=False,
            provenance=provenance,
            evidence=[],
            verification_state=VerificationState.OBSERVED,
            confidence=0.85,
            metadata=metadata or {},
        )

    def collect_tool_trace(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        output: Any,
        source_id: str,
        status: str = "success",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> CandidateSample:
        """Collect a validated tool execution trace."""
        if status != "success":
            raise ValueError(f"Cannot collect failed tool execution trace (status: {status}).")

        input_payload = {
            "tool": tool_name,
            "arguments": arguments,
        }
        input_text = json.dumps(input_payload, indent=2, sort_keys=True)
        target_text = json.dumps(output, indent=2, sort_keys=True) if isinstance(output, (dict, list)) else str(output)

        lineage_hash = self._generate_lineage_hash(source_id, f"{input_text}::{target_text}", tool_name)
        provenance = ProvenanceRecord(
            source_type=EligibleSource.TOOL_TRACE,
            source_id=source_id,
            actor=tool_name,
            lineage_hash=lineage_hash,
            is_simulation=False,
            metadata=metadata or {},
        )

        evidence = [
            EvidenceReference(
                source_type=SourceType.LOCAL_TOOL,
                snippet=f"Tool {tool_name} executed successfully with output: {target_text[:200]}",
                uri=f"tool://{tool_name}",
                confidence=1.0,
            )
        ]

        return CandidateSample(
            input_text=input_text,
            target_text=target_text,
            domain="tools",
            source_type=EligibleSource.TOOL_TRACE,
            is_synthetic=False,
            provenance=provenance,
            evidence=evidence,
            verification_state=VerificationState.VERIFIED,
            confidence=1.0,
            metadata=metadata or {},
        )

    @classmethod
    def research_lineage(cls, source_id: str, query: str, target: str) -> str:
        return cls._generate_lineage_hash(source_id, f"{query.strip()}::{target}", "researcher")

    def verified_research(self, item: MemoryItem | MemoryItemCreate) -> CandidateSample | None:
        """Build an eligible candidate from an active research conclusion with current support."""
        if (item.source_type != "verified_research" or item.is_simulation or not item.source_id
                or item.status != MemoryStatus.ACTIVE or item.provenance.get("state") != VerificationState.VERIFIED):
            return None
        try:
            if not isinstance(item.provenance["query"], str):
                return None
            evidence = [EvidenceReference.model_validate(ref) for ref in item.provenance["evidence"]]
            if not supported_target(item.content, evidence):
                return None
            sample = self.collect_research_summary(
                query=item.provenance["query"], summary=item.content,
                evidence_refs=evidence, source_id=item.source_id,
            )
        except (ValueError, TypeError, KeyError):
            return None
        if (sample.target_text != item.content
                or item.provenance.get("lineage") != sample.provenance.lineage_hash):
            return None
        return sample.model_copy(update={
            "verification_state": VerificationState.VERIFIED, "confidence": item.confidence,
        })

    def collect_research_summary(
        self,
        query: str,
        summary: str,
        evidence_refs: List[EvidenceReference],
        source_id: str,
        actor: str = "researcher",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> CandidateSample:
        """Collect a research summary supported by verifiable evidence references."""
        if not evidence_refs:
            raise ValueError("Research summary candidate requires at least one verifiable evidence reference.")

        cleaned_target = self.strip_raw_chain_of_thought(summary)
        if not cleaned_target:
            raise ValueError("Research summary is empty after stripping raw CoT.")

        lineage_hash = self._generate_lineage_hash(source_id, f"{query.strip()}::{cleaned_target}", actor)
        provenance = ProvenanceRecord(
            source_type=EligibleSource.RESEARCH_SUMMARY,
            source_id=source_id,
            actor=actor,
            lineage_hash=lineage_hash,
            is_simulation=False,
            transformations=["strip_raw_cot"] if cleaned_target != summary else [],
            metadata=metadata or {},
        )

        return CandidateSample(
            input_text=query.strip(),
            target_text=cleaned_target,
            domain="research",
            source_type=EligibleSource.RESEARCH_SUMMARY,
            is_synthetic=False,
            provenance=provenance,
            evidence=evidence_refs,
            # Retrieving references does not verify the generated claims.
            verification_state=VerificationState.UNKNOWN,
            confidence=0.0,
            metadata=metadata or {},
        )

    def collect_reasoning_conclusion(
        self,
        premise: str,
        conclusion: str,
        verification_state: VerificationState,
        confidence: float,
        source_id: str,
        actor: str = "verifier",
        evidence: Optional[List[EvidenceReference]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> CandidateSample:
        """Collect a structured reasoning conclusion with verified evidence."""
        cleaned_conclusion = self.strip_raw_chain_of_thought(conclusion)
        if not cleaned_conclusion:
            raise ValueError("Reasoning conclusion is empty after stripping raw CoT.")

        lineage_hash = self._generate_lineage_hash(source_id, f"{premise}::{cleaned_conclusion}", actor)
        provenance = ProvenanceRecord(
            source_type=EligibleSource.REASONING_CONCLUSION,
            source_id=source_id,
            actor=actor,
            lineage_hash=lineage_hash,
            is_simulation=False,
            transformations=["strip_raw_cot"] if cleaned_conclusion != conclusion else [],
            metadata=metadata or {},
        )

        return CandidateSample(
            input_text=premise.strip(),
            target_text=cleaned_conclusion,
            domain="reasoning",
            source_type=EligibleSource.REASONING_CONCLUSION,
            is_synthetic=False,
            provenance=provenance,
            evidence=evidence or [],
            verification_state=verification_state,
            confidence=confidence,
            metadata=metadata or {},
        )

    def collect_simulation_reflection(
        self,
        scenario: str,
        reflection: str,
        simulation_label: str,
        source_id: str,
        actor: str = "simulator",
        is_simulation: bool = True,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> CandidateSample:
        """Collect a simulation reflection ONLY when explicitly labeled."""
        if not is_simulation or not simulation_label:
            raise ValueError("Simulation reflections MUST have is_simulation=True and a non-empty simulation_label.")

        cleaned_reflection = self.strip_raw_chain_of_thought(reflection)
        if not cleaned_reflection:
            raise ValueError("Simulation reflection is empty after stripping raw CoT.")

        lineage_hash = self._generate_lineage_hash(source_id, f"{scenario}::{cleaned_reflection}", actor)
        provenance = ProvenanceRecord(
            source_type=EligibleSource.SIMULATION_REFLECTION,
            source_id=source_id,
            actor=actor,
            lineage_hash=lineage_hash,
            is_simulation=True,
            simulation_label=simulation_label,
            transformations=["strip_raw_cot"] if cleaned_reflection != reflection else [],
            metadata=metadata or {},
        )

        return CandidateSample(
            input_text=scenario.strip(),
            target_text=cleaned_reflection,
            domain="simulation",
            source_type=EligibleSource.SIMULATION_REFLECTION,
            is_synthetic=True,
            provenance=provenance,
            evidence=[],
            verification_state=VerificationState.SIMULATION,
            confidence=0.75,
            metadata=metadata or {},
        )
