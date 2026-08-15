"""Unit and integration tests for Contradiction Detection Engine and Conflict Resolver."""

from datetime import datetime, timezone
import pytest
from uuid import uuid4

from pydantic import ValidationError

from nova.learning.contradiction import (
    ConflictResolutionEngine,
    ConflictResolver,
    ConflictType,
    ContradictionDetector,
    PreservedClaimVersion,
    ResolutionAction,
)
from nova.learning.schemas import (
    AtomicClaim,
    EvidenceReference,
    ProvenanceRecord,
    SourceType,
    VerificationState,
)


def _make_claim(
    subject: str,
    predicate: str,
    obj: str,
    source_type: SourceType = SourceType.USER_INTERACTION,
    confidence: float = 0.5,
    state: VerificationState = VerificationState.UNKNOWN,
    actor: str = "user",
    evidence: list = None,
    metadata: dict = None,
) -> AtomicClaim:
    """Helper fixture to construct valid AtomicClaim instances."""
    prov = ProvenanceRecord(
        source_type=source_type,
        source_id="test_session",
        actor=actor,
        raw_text=f"{subject} {predicate} {obj}",
    )
    return AtomicClaim(
        subject=subject,
        predicate=predicate,
        object=obj,
        confidence=confidence,
        state=state,
        provenance=prov,
        evidence=evidence or [],
        metadata=metadata or {},
    )


class TestContradictionDetector:
    """Test suite for ContradictionDetector semantic conflict detection."""

    def test_tc_contr_01_direct_predicate_object_incompatibility(self):
        """TC-CONTR-01: Same subject and predicate with incompatible object values."""
        detector = ContradictionDetector()
        claim_a = _make_claim("Server", "environment", "production")
        claim_b = _make_claim("Server", "environment", "staging")

        res = detector.compare_claims(claim_a, claim_b)
        assert res.has_conflict is True
        assert res.conflict_type == ConflictType.INCOMPATIBLE_VALUE
        assert res.existing_claim_id == claim_a.claim_id
        assert res.candidate_claim_id == claim_b.claim_id
        assert "Incompatible value" in res.explanation

    def test_tc_contr_02_polarity_inversion_negation(self):
        """TC-CONTR-02: Direct logical polarity inversion / negation detection."""
        detector = ContradictionDetector()
        claim_a = _make_claim("Paris", "is_capital_of", "France")
        claim_b = _make_claim("Paris", "is_not_capital_of", "France")

        res = detector.compare_claims(claim_a, claim_b)
        assert res.has_conflict is True
        assert res.conflict_type == ConflictType.DIRECT_NEGATION
        assert "Direct negation detected" in res.explanation

    def test_tc_contr_03_compatible_multi_property_claims(self):
        """TC-CONTR-03: Orthogonal predicates for the same subject should not conflict."""
        detector = ContradictionDetector()
        claim_a = _make_claim("Python", "created_by", "Guido van Rossum")
        claim_b = _make_claim("Python", "paradigm", "multi-paradigm")

        res = detector.compare_claims(claim_a, claim_b)
        assert res.has_conflict is False
        assert res.conflict_type == ConflictType.NONE

    def test_tc_contr_04_equivalent_duplicate_claim(self):
        """TC-CONTR-04: Semantically equivalent claims are flagged as corroborating without conflict."""
        detector = ContradictionDetector()
        claim_a = _make_claim("NOVA", "role", "AI Assistant")
        claim_b = _make_claim("NOVA", "role", "AI Assistant")

        res = detector.compare_claims(claim_a, claim_b)
        assert res.has_conflict is False
        assert res.conflict_type == ConflictType.NONE
        assert "corroborating" in res.explanation.lower()

    def test_tc_contr_05_case_insensitive_and_normalized_matching(self):
        """TC-CONTR-05: Punctuation and casing normalization during conflict matching."""
        detector = ContradictionDetector()
        claim_a = _make_claim("DATABASE_PORT", "value", "5432")
        claim_b = _make_claim("database_port", "value", "3306")

        res = detector.compare_claims(claim_a, claim_b)
        assert res.has_conflict is True
        assert res.conflict_type == ConflictType.INCOMPATIBLE_VALUE

    def test_tc_contr_06_different_subjects_no_conflict(self):
        """TC-CONTR-06: Distinct subjects do not trigger conflict."""
        detector = ContradictionDetector()
        claim_a = _make_claim("Postgres", "port", "5432")
        claim_b = _make_claim("Redis", "port", "6379")

        res = detector.compare_claims(claim_a, claim_b)
        assert res.has_conflict is False
        assert res.conflict_type == ConflictType.NONE

    def test_scan_memory_conflicts(self):
        """Scanning a candidate claim against a list of stored claims returns all conflicts."""
        detector = ContradictionDetector()
        memories = [
            _make_claim("Postgres", "port", "5432"),
            _make_claim("Redis", "port", "6379"),
            _make_claim("Postgres", "license", "open-source"),
        ]
        candidate = _make_claim("Postgres", "port", "5433")

        conflicts = detector.scan_memory_conflicts(candidate, memories)
        assert len(conflicts) == 1
        assert conflicts[0].existing_claim_id == memories[0].claim_id


class TestConflictResolver:
    """Test suite for ConflictResolver and verification policy enforcement."""

    def test_tc_hist_01_dual_version_history_preservation(self):
        """TC-HIST-01: Authoritative user correction supersedes older memory while preserving history."""
        resolver = ConflictResolver()
        old_claim = _make_claim(
            subject="API_HOST",
            predicate="host",
            obj="localhost",
            source_type=SourceType.USER_INTERACTION,
            state=VerificationState.OBSERVED,
        )

        corr_evidence = EvidenceReference(
            source_type=SourceType.USER_CORRECTION,
            snippet="The API host was updated to api.nova.internal",
        )
        new_claim = _make_claim(
            subject="API_HOST",
            predicate="host",
            obj="api.nova.internal",
            source_type=SourceType.USER_CORRECTION,
            evidence=[corr_evidence],
        )

        updated_old, updated_new, res = resolver.resolve_conflict(old_claim, new_claim)

        # Both versions preserved
        assert updated_old.claim_id == old_claim.claim_id
        assert updated_new.claim_id == new_claim.claim_id

        # Verification states updated per policy
        assert updated_old.state == VerificationState.SUPERSEDED
        assert updated_new.state == VerificationState.VERIFIED

        # Revision linkage in metadata
        assert updated_old.metadata["superseded_by"] == str(new_claim.claim_id)
        assert updated_new.metadata["supersedes"] == str(old_claim.claim_id)
        assert len(updated_old.metadata["history_snapshots"]) == 1
        assert res.resolution_action == ResolutionAction.SUPERSEDE_EXISTING

    def test_tc_hist_02_unverified_model_claim_vs_verified_memory(self):
        """TC-HIST-02: High-confidence ungrounded model claim cannot override VERIFIED memory."""
        resolver = ConflictResolver()
        verified_memory = _make_claim(
            subject="Earth",
            predicate="shape",
            obj="oblate_spheroid",
            source_type=SourceType.EXTERNAL_SOURCE,
            state=VerificationState.VERIFIED,
            evidence=[EvidenceReference(source_type=SourceType.EXTERNAL_SOURCE, snippet="NASA geodetic data")],
        )

        # Model hallucinates flat earth with 0.99 confidence
        model_claim = _make_claim(
            subject="Earth",
            predicate="shape",
            obj="flat",
            source_type=SourceType.MODEL_OUTPUT,
            confidence=0.99,
            actor="nova",
        )

        updated_mem, updated_model, res = resolver.resolve_conflict(verified_memory, model_claim)

        # Existing memory stays VERIFIED
        assert updated_mem.state == VerificationState.VERIFIED
        # Model claim is rejected and marked CONTRADICTED
        assert updated_model.state == VerificationState.CONTRADICTED
        assert res.resolution_action == ResolutionAction.REJECT_CANDIDATE
        assert "Confidence score" in res.explanation

    def test_tc_hist_03_unresolved_symmetrical_dispute(self):
        """TC-HIST-03: Symmetrical ungrounded claims mark both CONTRADICTED pending arbitration."""
        resolver = ConflictResolver()
        claim_a = _make_claim(
            subject="Project",
            predicate="deadline",
            obj="Friday",
            source_type=SourceType.USER_INTERACTION,
        )
        claim_b = _make_claim(
            subject="Project",
            predicate="deadline",
            obj="Monday",
            source_type=SourceType.USER_INTERACTION,
        )

        updated_a, updated_b, res = resolver.resolve_conflict(claim_a, claim_b)
        assert updated_a.state == VerificationState.CONTRADICTED
        assert updated_b.state == VerificationState.CONTRADICTED
        assert res.resolution_action == ResolutionAction.MARK_CONTRADICTED
        assert updated_a.metadata["disputed_with"] == str(claim_b.claim_id)
        assert updated_b.metadata["disputed_with"] == str(claim_a.claim_id)

    def test_tc_hist_04_successive_revisions_chain(self):
        """TC-HIST-04: Successive revisions build an immutable historical chain."""
        resolver = ConflictResolver()
        v1 = _make_claim("Config", "max_workers", "4", source_type=SourceType.USER_CORRECTION)
        v2 = _make_claim("Config", "max_workers", "8", source_type=SourceType.USER_CORRECTION)
        v3 = _make_claim("Config", "max_workers", "16", source_type=SourceType.USER_CORRECTION)

        # Apply v1 -> v2
        old_v1, active_v2, _ = resolver.resolve_conflict(v1, v2)
        assert old_v1.state == VerificationState.SUPERSEDED
        assert len(old_v1.metadata["history_snapshots"]) == 1

        # Apply v2 -> v3
        old_v2, active_v3, _ = resolver.resolve_conflict(active_v2, v3)
        assert old_v2.state == VerificationState.SUPERSEDED
        assert active_v3.state == VerificationState.VERIFIED
        assert old_v2.metadata["superseded_by"] == str(v3.claim_id)
        assert active_v3.metadata["supersedes"] == str(v2.claim_id)

    def test_no_conflict_pass_through(self):
        """Non-conflicting claims pass through resolver unchanged."""
        resolver = ConflictResolver()
        claim_a = _make_claim("A", "rel", "1")
        claim_b = _make_claim("B", "rel", "2")

        out_a, out_b, res = resolver.resolve_conflict(claim_a, claim_b)
        assert out_a == claim_a
        assert out_b == claim_b
        assert res.has_conflict is False
