"""Learning, verification, experience extraction, contradiction, and hypothesis queue engine for Project NOVA."""

from nova.learning.contradiction import (
    ConflictResolver,
    ConflictType,
    ContradictionDetector,
    ContradictionResult,
    PreservedClaimVersion,
    ResolutionAction,
)
from nova.learning.extractor import ExperienceExtractor
from nova.learning.hypothesis_queue import (
    HypothesisQueue,
    HypothesisQueueConfig,
    QueueFilter,
    QueueItem,
    QueuePriority,
    QueueStats,
    QueueStatus,
)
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

# Alias for backward/spec compatibility
ConflictResolutionEngine = ConflictResolver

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
    "ContradictionDetector",
    "ConflictResolver",
    "ConflictResolutionEngine",
    "ConflictType",
    "ResolutionAction",
    "ContradictionResult",
    "PreservedClaimVersion",
    "GROUNDED_SOURCE_TYPES",
    "UNVERIFIED_SOURCE_TYPES",
    "can_transition",
    "evaluate_claim_state",
    "HypothesisQueue",
    "HypothesisQueueConfig",
    "QueueItem",
    "QueuePriority",
    "QueueStatus",
    "QueueFilter",
    "QueueStats",
]
