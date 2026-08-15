"""Contradiction Detection Engine and Conflict Resolution for Project NOVA.

Identifies semantic and factual conflicts across claims, preserves historical versions,
and enforces verification policies without allowing ungrounded confidence to override truth.
"""

from datetime import datetime, timezone
from enum import Enum
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from nova.learning.schemas import (
    AtomicClaim,
    EvidenceReference,
    SourceType,
    VerificationState,
)
from nova.learning.state import GROUNDED_SOURCE_TYPES, evaluate_claim_state


class ConflictType(str, Enum):
    """Categorical classification of conflict between claims."""

    NONE = "NONE"
    DIRECT_NEGATION = "DIRECT_NEGATION"
    INCOMPATIBLE_VALUE = "INCOMPATIBLE_VALUE"
    TEMPORAL_SUPERSEDENCE = "TEMPORAL_SUPERSEDENCE"
    UNRESOLVED_DISPUTE = "UNRESOLVED_DISPUTE"


class ResolutionAction(str, Enum):
    """Action taken when resolving a conflict."""

    NO_ACTION = "NO_ACTION"
    SUPERSEDE_EXISTING = "SUPERSEDE_EXISTING"
    REJECT_CANDIDATE = "REJECT_CANDIDATE"
    MARK_CONTRADICTED = "MARK_CONTRADICTED"
    FLAG_FOR_ARBITRATION = "FLAG_FOR_ARBITRATION"


class PreservedClaimVersion(BaseModel):
    """Immutable snapshot of a claim prior to conflict resolution or state update."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: UUID = Field(default_factory=uuid4, description="Unique snapshot identifier")
    claim_id: UUID = Field(..., description="ID of the original claim")
    subject: str = Field(..., description="Subject of the claim snapshot")
    predicate: str = Field(..., description="Predicate of the claim snapshot")
    object: str = Field(..., description="Object value of the claim snapshot")
    state: VerificationState = Field(..., description="Verification state at time of snapshot")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score at time of snapshot")
    evidence_ids: List[UUID] = Field(default_factory=list, description="IDs of evidence attached to snapshot")
    archived_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when version was archived",
    )
    reason: str = Field(..., description="Reason for archiving this version")


class ContradictionResult(BaseModel):
    """Detailed result of contradiction detection and conflict evaluation."""

    model_config = ConfigDict(extra="forbid")

    has_conflict: bool = Field(..., description="Whether a conflict was identified")
    conflict_type: ConflictType = Field(default=ConflictType.NONE, description="Classification of conflict")
    existing_claim_id: Optional[UUID] = Field(default=None, description="ID of existing memory claim in conflict")
    candidate_claim_id: Optional[UUID] = Field(default=None, description="ID of incoming candidate claim")
    explanation: str = Field(..., description="Detailed rationale explaining the conflict or compatibility")
    resolution_action: ResolutionAction = Field(
        default=ResolutionAction.NO_ACTION, description="Recommended resolution action"
    )
    preserved_history: List[PreservedClaimVersion] = Field(
        default_factory=list, description="Preserved historical snapshots"
    )


# Negation and polarity markers for semantic analysis
NEGATION_MARKERS: Set[str] = {
    "not", "no", "never", "is_not", "is not", "cannot", "does not", "doesn't",
    "isn't", "aren't", "false", "disproved", "disabled", "inactive", "stopped"
}

AFFIRMATIVE_MARKERS: Set[str] = {
    "is", "true", "enabled", "active", "running", "started", "proved", "verified"
}


def _normalize_token(text: str) -> str:
    """Normalize text token for semantic comparison (lowercase, trimmed, stripped of punctuation)."""
    text = text.lower().strip()
    return re.sub(r"[^\w\s]", "", text)


def _is_negation_pair(pred_a: str, obj_a: str, pred_b: str, obj_b: str) -> bool:
    """Check if two predicate-object pairs constitute a direct logical negation of one another."""
    norm_p_a = _normalize_token(pred_a)
    norm_p_b = _normalize_token(pred_b)
    norm_o_a = _normalize_token(obj_a)
    norm_o_b = _normalize_token(obj_b)

    # Predicate polarity inversion
    if norm_p_a in NEGATION_MARKERS and norm_p_b in AFFIRMATIVE_MARKERS and norm_o_a == norm_o_b:
        return True
    if norm_p_b in NEGATION_MARKERS and norm_p_a in AFFIRMATIVE_MARKERS and norm_o_a == norm_o_b:
        return True

    # Object boolean / state polarity inversion
    boolean_inversions = {
        ("true", "false"), ("false", "true"),
        ("enabled", "disabled"), ("disabled", "enabled"),
        ("running", "stopped"), ("stopped", "running"),
        ("active", "inactive"), ("inactive", "active"),
        ("yes", "no"), ("no", "yes"),
    }
    if norm_p_a == norm_p_b and (norm_o_a, norm_o_b) in boolean_inversions:
        return True

    # Prefix negation check (e.g. "is_capital_of" vs "is_not_capital_of")
    if norm_p_a.startswith("not_") or norm_p_a.startswith("is_not_"):
        stripped = re.sub(r"^(not_|is_not_)", "", norm_p_a)
        if stripped in norm_p_b and norm_o_a == norm_o_b:
            return True
    if norm_p_b.startswith("not_") or norm_p_b.startswith("is_not_"):
        stripped = re.sub(r"^(not_|is_not_)", "", norm_p_b)
        if stripped in norm_p_a and norm_o_a == norm_o_b:
            return True

    return False


class ContradictionDetector:
    """Detects factual contradictions, semantic negations, and conflicting claims."""

    def compare_claims(self, existing_claim: AtomicClaim, candidate_claim: AtomicClaim) -> ContradictionResult:
        """Compare an existing stored claim against a candidate claim.

        Evaluates subject alignment, predicate compatibility, and object values.
        """
        norm_subj_a = _normalize_token(existing_claim.subject)
        norm_subj_b = _normalize_token(candidate_claim.subject)

        # If subjects do not match, claims are about different entities -> No Conflict
        if norm_subj_a != norm_subj_b:
            return ContradictionResult(
                has_conflict=False,
                conflict_type=ConflictType.NONE,
                existing_claim_id=existing_claim.claim_id,
                candidate_claim_id=candidate_claim.claim_id,
                explanation="Claims refer to different subjects.",
                resolution_action=ResolutionAction.NO_ACTION,
            )

        norm_pred_a = _normalize_token(existing_claim.predicate)
        norm_pred_b = _normalize_token(candidate_claim.predicate)
        norm_obj_a = _normalize_token(existing_claim.object)
        norm_obj_b = _normalize_token(candidate_claim.object)

        # Exact match / Duplicate claim -> No Conflict (Corroboration)
        if norm_pred_a == norm_pred_b and norm_obj_a == norm_obj_b:
            return ContradictionResult(
                has_conflict=False,
                conflict_type=ConflictType.NONE,
                existing_claim_id=existing_claim.claim_id,
                candidate_claim_id=candidate_claim.claim_id,
                explanation="Claims are semantically equivalent (corroborating).",
                resolution_action=ResolutionAction.NO_ACTION,
            )

        # Check for direct logical negation
        if _is_negation_pair(
            existing_claim.predicate, existing_claim.object,
            candidate_claim.predicate, candidate_claim.object,
        ):
            return ContradictionResult(
                has_conflict=True,
                conflict_type=ConflictType.DIRECT_NEGATION,
                existing_claim_id=existing_claim.claim_id,
                candidate_claim_id=candidate_claim.claim_id,
                explanation=f"Direct negation detected for subject '{existing_claim.subject}': "
                            f"'{existing_claim.predicate} {existing_claim.object}' vs "
                            f"'{candidate_claim.predicate} {candidate_claim.object}'.",
                resolution_action=ResolutionAction.FLAG_FOR_ARBITRATION,
            )

        # Same predicate with mutually incompatible objects
        if norm_pred_a == norm_pred_b and norm_obj_a != norm_obj_b:
            return ContradictionResult(
                has_conflict=True,
                conflict_type=ConflictType.INCOMPATIBLE_VALUE,
                existing_claim_id=existing_claim.claim_id,
                candidate_claim_id=candidate_claim.claim_id,
                explanation=f"Incompatible value for predicate '{existing_claim.predicate}' on subject "
                            f"'{existing_claim.subject}': '{existing_claim.object}' vs '{candidate_claim.object}'.",
                resolution_action=ResolutionAction.FLAG_FOR_ARBITRATION,
            )

        # Different predicates on same entity that are mutually orthogonal -> No Conflict
        return ContradictionResult(
            has_conflict=False,
            conflict_type=ConflictType.NONE,
            existing_claim_id=existing_claim.claim_id,
            candidate_claim_id=candidate_claim.claim_id,
            explanation=f"Distinct non-conflicting predicates for subject '{existing_claim.subject}'.",
            resolution_action=ResolutionAction.NO_ACTION,
        )

    def scan_memory_conflicts(
        self, candidate_claim: AtomicClaim, memory_claims: List[AtomicClaim]
    ) -> List[ContradictionResult]:
        """Scan a candidate claim against an entire collection of stored memory claims."""
        conflicts: List[ContradictionResult] = []
        for mem in memory_claims:
            # Skip comparing against superseded versions or self
            if mem.claim_id == candidate_claim.claim_id:
                continue
            res = self.compare_claims(mem, candidate_claim)
            if res.has_conflict:
                conflicts.append(res)
        return conflicts


class ConflictResolver:
    """Applies verification policies to resolve contradictions while preserving immutable history."""

    def __init__(self, detector: Optional[ContradictionDetector] = None):
        self.detector = detector or ContradictionDetector()

    def resolve_conflict(
        self, existing_claim: AtomicClaim, candidate_claim: AtomicClaim
    ) -> Tuple[AtomicClaim, AtomicClaim, ContradictionResult]:
        """Resolve a conflict between an existing memory claim and a candidate claim.

        Enforces rules:
        1. Both versions are ALWAYS preserved in history.
        2. Grounded authoritative sources (USER_CORRECTION, LOCAL_TOOL, EXTERNAL_SOURCE)
           supersede older or unverified memories.
        3. Model confidence alone NEVER overrides verified memories.
        4. Symmetrical ungrounded claims result in CONTRADICTED / UNRESOLVED status.

        Returns:
            Tuple[updated_existing, updated_candidate, contradiction_result]
        """
        detection = self.detector.compare_claims(existing_claim, candidate_claim)

        if not detection.has_conflict:
            return existing_claim, candidate_claim, detection

        # Create immutable snapshot of existing claim prior to mutation
        existing_snapshot = PreservedClaimVersion(
            claim_id=existing_claim.claim_id,
            subject=existing_claim.subject,
            predicate=existing_claim.predicate,
            object=existing_claim.object,
            state=existing_claim.state,
            confidence=existing_claim.confidence,
            evidence_ids=[e.evidence_id for e in existing_claim.evidence],
            reason=f"Archived due to conflict with candidate claim {candidate_claim.claim_id}",
        )

        history: List[PreservedClaimVersion] = list(
            existing_claim.metadata.get("history_snapshots", [])
        )
        history.append(existing_snapshot)

        candidate_is_grounded = candidate_claim.provenance.source_type in GROUNDED_SOURCE_TYPES or any(
            e.source_type in GROUNDED_SOURCE_TYPES for e in candidate_claim.evidence
        )
        existing_is_grounded = existing_claim.provenance.source_type in GROUNDED_SOURCE_TYPES or any(
            e.source_type in GROUNDED_SOURCE_TYPES for e in existing_claim.evidence
        )

        now = datetime.now(timezone.utc)

        # Policy Rule 1: Authoritative Grounded Candidate (e.g. User Correction / Tool Execution)
        if candidate_is_grounded and (
            not existing_is_grounded or candidate_claim.provenance.source_type == SourceType.USER_CORRECTION
            or candidate_claim.created_at >= existing_claim.created_at
        ):
            # Existing claim becomes SUPERSEDED
            updated_existing = existing_claim.model_copy(
                update={
                    "state": VerificationState.SUPERSEDED,
                    "updated_at": now,
                    "metadata": {
                        **existing_claim.metadata,
                        "superseded_by": str(candidate_claim.claim_id),
                        "history_snapshots": [s.model_dump() for s in history],
                    },
                }
            )

            # Candidate claim is evaluated per grounded evidence
            cand_state, cand_reason = evaluate_claim_state(candidate_claim)
            updated_candidate = candidate_claim.model_copy(
                update={
                    "state": cand_state,
                    "updated_at": now,
                    "metadata": {
                        **candidate_claim.metadata,
                        "supersedes": str(existing_claim.claim_id),
                        "resolution_note": f"Superseded prior claim {existing_claim.claim_id}: {cand_reason}",
                    },
                }
            )

            detection.resolution_action = ResolutionAction.SUPERSEDE_EXISTING
            detection.explanation = (
                f"Existing claim {existing_claim.claim_id} SUPERSEDED by authoritative candidate "
                f"{candidate_claim.claim_id} ({candidate_claim.provenance.source_type.value}). "
                f"History preserved."
            )
            detection.preserved_history = history
            return updated_existing, updated_candidate, detection

        # Policy Rule 2: Unverified/Model Candidate vs Verified Grounded Memory
        if existing_claim.state == VerificationState.VERIFIED and not candidate_is_grounded:
            # Existing verified memory remains VERIFIED
            updated_existing = existing_claim.model_copy(
                update={
                    "metadata": {
                        **existing_claim.metadata,
                        "challenged_by": str(candidate_claim.claim_id),
                    }
                }
            )

            # Candidate claim is marked CONTRADICTED / Rejected
            updated_candidate = candidate_claim.model_copy(
                update={
                    "state": VerificationState.CONTRADICTED,
                    "updated_at": now,
                    "metadata": {
                        **candidate_claim.metadata,
                        "contradicted_by": str(existing_claim.claim_id),
                        "rejection_reason": "Candidate claim contradicts established VERIFIED memory without grounded evidence.",
                    },
                }
            )

            detection.resolution_action = ResolutionAction.REJECT_CANDIDATE
            detection.explanation = (
                f"Candidate claim {candidate_claim.claim_id} rejected and marked CONTRADICTED. "
                f"Existing claim {existing_claim.claim_id} remains VERIFIED. "
                f"Confidence score ({candidate_claim.confidence}) alone cannot override verified truth."
            )
            detection.preserved_history = history
            return updated_existing, updated_candidate, detection

        # Policy Rule 3: Unresolved Dispute between unverified or competing claims
        updated_existing = existing_claim.model_copy(
            update={
                "state": VerificationState.CONTRADICTED,
                "updated_at": now,
                "metadata": {
                    **existing_claim.metadata,
                    "disputed_with": str(candidate_claim.claim_id),
                    "history_snapshots": [s.model_dump() for s in history],
                },
            }
        )

        updated_candidate = candidate_claim.model_copy(
            update={
                "state": VerificationState.CONTRADICTED,
                "updated_at": now,
                "metadata": {
                    **candidate_claim.metadata,
                    "disputed_with": str(existing_claim.claim_id),
                },
            }
        )

        detection.resolution_action = ResolutionAction.MARK_CONTRADICTED
        detection.explanation = (
            f"Mutual contradiction between claims {existing_claim.claim_id} and {candidate_claim.claim_id}. "
            f"Both marked CONTRADICTED pending definitive verification evidence."
        )
        detection.preserved_history = history
        return updated_existing, updated_candidate, detection


# Alias for compatibility
ConflictResolutionEngine = ConflictResolver

