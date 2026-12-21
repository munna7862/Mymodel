"""Shared training-data fixture builders for unit/integration tests."""
from __future__ import annotations

from nova.learning.schemas import EvidenceReference, SourceType, VerificationState
from nova.training.candidate_collector import CandidateSample, EligibleSource, ProvenanceRecord


def create_sample(text_id: int) -> CandidateSample:
    """Create a valid verified CandidateSample for scheduler and learning-gate tests."""
    return CandidateSample(
        input_text=f"Explain concept {text_id} clearly and with detailed technical context.",
        target_text=f"Concept {text_id} represents an architectural mechanism designed for safety.",
        domain="general",
        source_type=EligibleSource.VERIFIED_CORRECTION,
        provenance=ProvenanceRecord(
            source_type=EligibleSource.VERIFIED_CORRECTION,
            source_id=f"src_{text_id}",
            actor="expert_user",
            lineage_hash=f"hash_{text_id:04d}",
        ),
        evidence=[
            EvidenceReference(
                source_type=SourceType.USER_CORRECTION,
                snippet=f"Snippet proof {text_id}",
                uri=f"doc://{text_id}",
                confidence=0.95,
            )
        ],
        verification_state=VerificationState.VERIFIED,
    )
