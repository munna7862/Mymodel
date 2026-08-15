"""Pydantic schemas and domain models for Experience Extraction, Provenance, and Verification."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class VerificationState(str, Enum):
    """Categorical verification state of a claim or memory, strictly decoupled from numeric confidence."""

    OBSERVED = "OBSERVED"
    VERIFIED = "VERIFIED"
    PROBABLE = "PROBABLE"
    HYPOTHESIS = "HYPOTHESIS"
    SIMULATION = "SIMULATION"
    UNKNOWN = "UNKNOWN"
    CONTRADICTED = "CONTRADICTED"
    SUPERSEDED = "SUPERSEDED"


class SourceType(str, Enum):
    """Explicitly typed origins of claims and evidence."""

    USER_INTERACTION = "USER_INTERACTION"
    USER_CORRECTION = "USER_CORRECTION"
    INTERNAL_MEMORY = "INTERNAL_MEMORY"
    MODEL_KNOWLEDGE = "MODEL_KNOWLEDGE"
    MODEL_OUTPUT = "MODEL_OUTPUT"
    LOCAL_TOOL = "LOCAL_TOOL"
    EXTERNAL_SOURCE = "EXTERNAL_SOURCE"
    MULTI_AGENT_CONSENSUS = "MULTI_AGENT_CONSENSUS"
    SIMULATION = "SIMULATION"


class EvidenceReference(BaseModel):
    """Verifiable proof or reference corroborating or refuting a claim."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: UUID = Field(default_factory=uuid4, description="Unique identifier for the evidence")
    source_type: SourceType = Field(..., description="Origin source type of the evidence")
    snippet: str = Field(..., min_length=1, max_length=10000, description="Text snippet, tool output or citation")
    uri: Optional[str] = Field(default=None, max_length=1024, description="URI, file path or tool invocation ID")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Evidence reliability or tool confidence")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when evidence was recorded",
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional context or tool metadata")


class ProvenanceRecord(BaseModel):
    """Mandatory provenance metadata tracing origin, context and actors for every extracted claim."""

    model_config = ConfigDict(extra="forbid")

    provenance_id: UUID = Field(default_factory=uuid4, description="Unique identifier for the provenance record")
    source_type: SourceType = Field(..., description="Source type where the claim originated")
    source_id: str = Field(..., min_length=1, max_length=256, description="Identifier of the origin interaction, session, or tool")
    actor: str = Field(default="user", min_length=1, max_length=128, description="Actor initiating or generating the claim (e.g. user, nova, critic)")
    raw_text: str = Field(..., min_length=1, max_length=50000, description="Raw input text or utterance from which the claim was extracted")
    is_simulation: bool = Field(default=False, description="Whether this interaction occurred in a simulation/dream environment")
    context_id: Optional[str] = Field(default=None, max_length=256, description="Session, conversation, or simulation context identifier")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when interaction occurred",
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary provenance metadata")


class AtomicClaim(BaseModel):
    """Structured Subject-Predicate-Object claim with decoupled confidence and verification state."""

    model_config = ConfigDict(extra="forbid")

    claim_id: UUID = Field(default_factory=uuid4, description="Unique identifier for the atomic claim")
    subject: str = Field(..., min_length=1, max_length=512, description="Entity or topic of the claim")
    predicate: str = Field(..., min_length=1, max_length=256, description="Relation or property being asserted")
    object: str = Field(..., min_length=1, max_length=4096, description="Target value, state, or assertion object")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="Numeric confidence score [0.0, 1.0]")
    state: VerificationState = Field(
        default=VerificationState.UNKNOWN,
        description="Categorical verification state, strictly decoupled from confidence",
    )
    provenance: ProvenanceRecord = Field(..., description="Mandatory provenance tracing origin of the claim")
    evidence: List[EvidenceReference] = Field(default_factory=list, description="Verifiable proof references")
    is_simulation: bool = Field(default=False, description="Whether claim originated from a simulation")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when claim was created",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when claim state was last evaluated",
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional claim attributes")


class ExtractionRequest(BaseModel):
    """Request model for experience extraction."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(default="", min_length=0, max_length=50000, description="Input text to extract claims from")
    source_type: SourceType = Field(default=SourceType.USER_INTERACTION, description="Origin source type")
    source_id: str = Field(default="session_default", min_length=1, max_length=256, description="Origin source identifier")
    actor: str = Field(default="user", min_length=1, max_length=128, description="Actor creating the text")
    is_simulation: bool = Field(default=False, description="Whether input is from a simulation")
    context_id: Optional[str] = Field(default=None, max_length=256, description="Context or conversation ID")
    filter_conversational_noise: bool = Field(
        default=True,
        description="Whether to discard non-durable conversational pleasantries (e.g. 'hello', 'thanks')",
    )


class ExtractionResponse(BaseModel):
    """Response model for experience extraction."""

    model_config = ConfigDict(extra="forbid")

    claims: List[AtomicClaim] = Field(default_factory=list, description="Extracted atomic claims")
    total_extracted: int = Field(default=0, ge=0, description="Number of claims extracted")
    filtered_count: int = Field(default=0, ge=0, description="Number of candidate claims filtered as noise")


class VerificationRequest(BaseModel):
    """Request to evaluate the verification state of a claim."""

    model_config = ConfigDict(extra="forbid")

    claim: AtomicClaim = Field(..., description="The atomic claim to verify")
    new_evidence: Optional[List[EvidenceReference]] = Field(
        default=None, description="Optional new evidence to append and evaluate"
    )


class VerificationResponse(BaseModel):
    """Result of verification policy evaluation."""

    model_config = ConfigDict(extra="forbid")

    claim_id: UUID = Field(..., description="ID of the evaluated claim")
    previous_state: VerificationState = Field(..., description="State prior to evaluation")
    current_state: VerificationState = Field(..., description="State resulting from evaluation")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Numeric confidence score")
    verified: bool = Field(..., description="True if state is VERIFIED")
    reasoning: str = Field(..., description="Human-readable policy rationale explaining the state transition")
