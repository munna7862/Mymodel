"""Learning, verification and experience extraction module for Project NOVA."""

from nova.learning.extractor import ExperienceExtractor
from nova.learning.schemas import (
    AtomicClaim,
    EvidenceReference,
    ExtractionRequest,
    ExtractionResponse,
    ProvenanceRecord,
    SourceType,
    VerificationRequest,
    VerificationResponse,
    VerificationState,
)
from nova.learning.state import (
    GROUNDED_SOURCE_TYPES,
    UNVERIFIED_SOURCE_TYPES,
    can_transition,
    evaluate_claim_state,
)
from nova.learning.verifier import VerificationPolicyEngine

__all__ = [
    "AtomicClaim",
    "EvidenceReference",
    "ExtractionRequest",
    "ExtractionResponse",
    "ProvenanceRecord",
    "SourceType",
    "VerificationRequest",
    "VerificationResponse",
    "VerificationState",
    "ExperienceExtractor",
    "VerificationPolicyEngine",
    "GROUNDED_SOURCE_TYPES",
    "UNVERIFIED_SOURCE_TYPES",
    "can_transition",
    "evaluate_claim_state",
]
