"""Comprehensive test suite for Experience Extraction, Provenance, and Verification State (Sprint 05)."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from nova.learning import (
    AtomicClaim,
    EvidenceReference,
    ExperienceExtractor,
    ExtractionRequest,
    ExtractionResponse,
    ProvenanceRecord,
    SourceType,
    VerificationPolicyEngine,
    VerificationRequest,
    VerificationResponse,
    VerificationState,
    can_transition,
    evaluate_claim_state,
)


# ============================================================================
# Suite 1: Atomic Claim Extraction & Mandatory Provenance (TC-EXT)
# ============================================================================


class TestAtomicClaimExtraction:
    """Test suite for parsing interactions into structured SPO claims with mandatory provenance."""

    def test_tc_ext_01_standard_interaction_claim_extraction(self):
        """TC-EXT-01: Extract atomic claim with subject, predicate, object and provenance."""
        extractor = ExperienceExtractor(default_confidence=0.85)
        request = ExtractionRequest(
            text="Python 3.12 was released in October 2023.",
            source_type=SourceType.USER_INTERACTION,
            source_id="session_test_01",
            actor="user",
        )

        response = extractor.extract_claims(request)
        assert response.total_extracted >= 1
        claim = response.claims[0]

        assert claim.subject.lower() == "python 3.12"
        assert claim.predicate.lower() == "released_in"
        assert "october 2023" in claim.object.lower()
        assert claim.provenance.source_type == SourceType.USER_INTERACTION
        assert claim.provenance.source_id == "session_test_01"
        assert claim.provenance.actor == "user"
        assert claim.state == VerificationState.OBSERVED
        assert claim.confidence == 0.85

    def test_tc_ext_02_mandatory_provenance_validation(self):
        """TC-EXT-02: Instantiating AtomicClaim without valid ProvenanceRecord must fail."""
        with pytest.raises(ValidationError):
            AtomicClaim(
                subject="FastAPI",
                predicate="is",
                object="a web framework",
                confidence=0.9,
                state=VerificationState.HYPOTHESIS,
                # Missing provenance
            )  # type: ignore

    def test_tc_ext_03_multi_claim_utterance_extraction(self):
        """TC-EXT-03: Multi-statement input extracts multiple independent claims."""
        extractor = ExperienceExtractor()
        request = ExtractionRequest(
            text="SQLite is an embedded database. ChromaDB is a vector store.",
            source_type=SourceType.USER_INTERACTION,
            source_id="session_multi_01",
        )

        response = extractor.extract_claims(request)
        assert len(response.claims) == 2
        assert response.claims[0].subject.lower() == "sqlite"
        assert response.claims[1].subject.lower() == "chromadb"
        assert all(c.provenance.source_id == "session_multi_01" for c in response.claims)

    def test_tc_ext_04_conversational_chitchat_filtering(self):
        """TC-EXT-04: Non-durable social pleasantries are filtered out cleanly."""
        extractor = ExperienceExtractor()
        noise_utterances = [
            "Hello there!",
            "Hi!",
            "Thank you so much!",
            "Good morning",
            "Thanks",
            "Ok",
            "Cool",
            "How are you?",
            "Goodbye!",
        ]

        for text in noise_utterances:
            request = ExtractionRequest(
                text=text,
                source_type=SourceType.USER_INTERACTION,
                filter_conversational_noise=True,
            )
            response = extractor.extract_claims(request)
            assert len(response.claims) == 0, f"Expected noise '{text}' to be filtered"
            assert response.filtered_count == 1

    def test_tc_ext_05_evidence_references_linkage(self):
        """TC-EXT-05: Claims retain associated evidence references."""
        extractor = ExperienceExtractor()
        evidence = [
            EvidenceReference(
                source_type=SourceType.LOCAL_TOOL,
                snippet="pytest test_vector.py -> 100% passed",
                uri="tool://pytest",
                confidence=1.0,
            )
        ]
        request = ExtractionRequest(
            text="Vector index rebuild is fully verified.",
            source_type=SourceType.LOCAL_TOOL,
            source_id="tool_exec_99",
        )

        response = extractor.extract_claims(request, evidence=evidence)
        assert len(response.claims) >= 1
        claim = response.claims[0]
        assert len(claim.evidence) == 1
        assert claim.evidence[0].source_type == SourceType.LOCAL_TOOL
        assert claim.state == VerificationState.VERIFIED


# ============================================================================
# Suite 2: Knowledge State Classifier & Decoupled Confidence (TC-KSE)
# ============================================================================


class TestKnowledgeStateClassifier:
    """Test suite for state classification and orthogonal confidence decoupling."""

    def test_tc_kse_01_full_state_enum_conformance(self):
        """TC-KSE-01: Verify all 8 required states exist in enum."""
        expected_states = {
            "OBSERVED",
            "VERIFIED",
            "PROBABLE",
            "HYPOTHESIS",
            "SIMULATION",
            "UNKNOWN",
            "CONTRADICTED",
            "SUPERSEDED",
        }
        actual_states = {s.value for s in VerificationState}
        assert expected_states == actual_states

    def test_tc_kse_02_confidence_decoupled_from_state(self):
        """TC-KSE-02: High model confidence (0.99) does not automatically confer VERIFIED state."""
        prov = ProvenanceRecord(
            source_type=SourceType.MODEL_KNOWLEDGE,
            source_id="model_infer_01",
            raw_text="The quantum entanglement speed is instantaneous.",
        )
        claim = AtomicClaim(
            subject="Quantum entanglement speed",
            predicate="is",
            object="instantaneous",
            confidence=0.99,
            state=VerificationState.UNKNOWN,
            provenance=prov,
        )

        state, reasoning = evaluate_claim_state(claim)
        assert state == VerificationState.PROBABLE
        assert state != VerificationState.VERIFIED
        assert "high model confidence does not confer VERIFIED state" in reasoning

    def test_tc_kse_03_low_confidence_verified_observation(self):
        """TC-KSE-03: Low confidence tool output still achieves VERIFIED state."""
        prov = ProvenanceRecord(
            source_type=SourceType.LOCAL_TOOL,
            source_id="noisy_sensor_01",
            raw_text="Temperature is 23.5 C.",
        )
        claim = AtomicClaim(
            subject="Room temperature",
            predicate="is",
            object="23.5 C",
            confidence=0.35,  # Low numeric confidence
            state=VerificationState.UNKNOWN,
            provenance=prov,
        )

        state, _ = evaluate_claim_state(claim)
        assert state == VerificationState.VERIFIED
        assert claim.confidence == 0.35  # Orthogonal preservation

    def test_tc_kse_04_serialization_roundtrip(self):
        """TC-KSE-04: AtomicClaim serialization to JSON/dict preserves all enum types and fields."""
        prov = ProvenanceRecord(
            source_type=SourceType.USER_CORRECTION,
            source_id="correction_01",
            raw_text="NOVA 2.0 runs Dolphin 3B, not Llama 3.",
        )
        claim = AtomicClaim(
            subject="NOVA 2.0 model",
            predicate="uses",
            object="Dolphin 3B",
            confidence=1.0,
            state=VerificationState.VERIFIED,
            provenance=prov,
        )

        claim_json = claim.model_dump_json()
        deserialized = AtomicClaim.model_validate_json(claim_json)
        assert deserialized.claim_id == claim.claim_id
        assert deserialized.state == VerificationState.VERIFIED
        assert deserialized.provenance.source_type == SourceType.USER_CORRECTION


# ============================================================================
# Suite 3: Verification Policy Engine & Anti-Self-Verification (TC-VER)
# ============================================================================


class TestVerificationPolicyEngine:
    """Test suite for VerificationPolicyEngine safety invariants."""

    @pytest.fixture
    def verifier(self):
        return VerificationPolicyEngine()

    def test_tc_ver_01_anti_self_verification_policy(self, verifier):
        """TC-VER-01: Model output cannot self-verify without external ground truth."""
        prov = ProvenanceRecord(
            source_type=SourceType.MODEL_OUTPUT,
            source_id="reasoning_step_42",
            raw_text="Paris is the capital of France.",
        )
        claim = AtomicClaim(
            subject="Paris",
            predicate="is_capital_of",
            object="France",
            confidence=0.98,
            state=VerificationState.HYPOTHESIS,
            provenance=prov,
        )

        res = verifier.evaluate_verification(claim)
        assert not res.verified
        assert res.current_state in (VerificationState.PROBABLE, VerificationState.HYPOTHESIS)
        assert res.current_state != VerificationState.VERIFIED

    def test_tc_ver_02_user_correction_grounding(self, verifier):
        """TC-VER-02: User correction upgrades claim to VERIFIED."""
        prov = ProvenanceRecord(
            source_type=SourceType.USER_INTERACTION,
            source_id="chat_01",
            raw_text="The server port is 8000.",
        )
        claim = AtomicClaim(
            subject="Server port",
            predicate="is",
            object="8000",
            confidence=0.5,
            state=VerificationState.OBSERVED,
            provenance=prov,
        )

        correction_evidence = [
            EvidenceReference(
                source_type=SourceType.USER_CORRECTION,
                snippet="Correction: The actual server port is 8080, not 8000.",
            )
        ]

        res = verifier.evaluate_verification(claim, new_evidence=correction_evidence)
        assert res.verified
        assert res.current_state == VerificationState.VERIFIED

    def test_tc_ver_03_local_tool_execution_grounding(self, verifier):
        """TC-VER-03: Local tool execution verifies an empirical claim."""
        prov = ProvenanceRecord(
            source_type=SourceType.MODEL_KNOWLEDGE,
            source_id="model_01",
            raw_text="Python version is 3.12.",
        )
        claim = AtomicClaim(
            subject="Python runtime",
            predicate="version_is",
            object="3.12",
            confidence=0.5,
            state=VerificationState.HYPOTHESIS,
            provenance=prov,
        )

        tool_evidence = [
            EvidenceReference(
                source_type=SourceType.LOCAL_TOOL,
                snippet="sys.version_info(major=3, minor=12, micro=0)",
                uri="tool://python/sys_info",
            )
        ]

        res = verifier.evaluate_verification(claim, new_evidence=tool_evidence)
        assert res.verified
        assert res.current_state == VerificationState.VERIFIED

    def test_tc_ver_04_external_source_grounding(self, verifier):
        """TC-VER-04: External authoritative source verifies claim."""
        prov = ProvenanceRecord(
            source_type=SourceType.MODEL_KNOWLEDGE,
            source_id="model_01",
            raw_text="HTTP status 404 indicates Not Found.",
        )
        claim = AtomicClaim(
            subject="HTTP status 404",
            predicate="means",
            object="Not Found",
            confidence=0.8,
            state=VerificationState.HYPOTHESIS,
            provenance=prov,
        )

        ext_evidence = [
            EvidenceReference(
                source_type=SourceType.EXTERNAL_SOURCE,
                snippet="RFC 9110 Section 15.5.5: 404 Not Found",
                uri="https://www.rfc-editor.org/rfc/rfc9110",
            )
        ]

        res = verifier.evaluate_verification(claim, new_evidence=ext_evidence)
        assert res.verified
        assert res.current_state == VerificationState.VERIFIED

    def test_tc_ver_05_multi_agent_consensus(self, verifier):
        """TC-VER-05: Multi-agent consensus provides verification grounding."""
        prov = ProvenanceRecord(
            source_type=SourceType.MODEL_OUTPUT,
            source_id="agent_critic_01",
            raw_text="The optimal batch size for RTX 3050 is 1 with gradient accumulation.",
        )
        claim = AtomicClaim(
            subject="RTX 3050 batch size",
            predicate="is",
            object="1 with gradient accumulation",
            confidence=0.7,
            state=VerificationState.HYPOTHESIS,
            provenance=prov,
        )

        consensus_evidence = [
            EvidenceReference(
                source_type=SourceType.MULTI_AGENT_CONSENSUS,
                snippet="Consensus reached across 3 evaluation agents.",
            )
        ]

        res = verifier.evaluate_verification(claim, new_evidence=consensus_evidence)
        assert res.verified
        assert res.current_state == VerificationState.VERIFIED

    def test_tc_ver_06_contradiction_detection(self, verifier):
        """TC-VER-06: Detect contradictions when subject and predicate match but objects conflict."""
        claim1 = AtomicClaim(
            subject="Database engine",
            predicate="is",
            object="SQLite",
            confidence=1.0,
            state=VerificationState.VERIFIED,
            provenance=ProvenanceRecord(
                source_type=SourceType.INTERNAL_MEMORY,
                source_id="mem_01",
                raw_text="Authoritative DB is SQLite",
            ),
        )

        claim2 = AtomicClaim(
            subject="Database engine",
            predicate="is",
            object="PostgreSQL",
            confidence=0.9,
            state=VerificationState.HYPOTHESIS,
            provenance=ProvenanceRecord(
                source_type=SourceType.MODEL_KNOWLEDGE,
                source_id="model_02",
                raw_text="Authoritative DB is PostgreSQL",
            ),
        )

        is_contra, reason = verifier.detect_contradiction(claim1, claim2)
        assert is_contra is True
        assert "Contradiction on subject" in reason
        assert "SQLite" in reason
        assert "PostgreSQL" in reason


# ============================================================================
# Suite 4: Simulation Memory Quarantine (TC-SIM)
# ============================================================================


class TestSimulationQuarantine:
    """Test suite for simulation/dream memory isolation."""

    def test_tc_sim_01_simulation_claim_isolation(self):
        """TC-SIM-01: Extracted claims from simulation are initialized in SIMULATION state."""
        extractor = ExperienceExtractor()
        request = ExtractionRequest(
            text="The hypothetical robot navigated the maze in 12 steps.",
            source_type=SourceType.SIMULATION,
            source_id="sim_run_001",
            actor="simulator",
            is_simulation=True,
        )

        response = extractor.extract_claims(request)
        assert len(response.claims) >= 1
        claim = response.claims[0]
        assert claim.is_simulation is True
        assert claim.state == VerificationState.SIMULATION

    def test_tc_sim_02_simulation_cannot_verify_directly(self):
        """TC-SIM-02: Simulation claims cannot transition to VERIFIED without non-simulation grounding."""
        verifier = VerificationPolicyEngine()
        prov = ProvenanceRecord(
            source_type=SourceType.SIMULATION,
            source_id="sim_session_42",
            raw_text="Hypothetical quantum engine achieved 99% efficiency.",
            is_simulation=True,
        )
        claim = AtomicClaim(
            subject="Quantum engine",
            predicate="efficiency_is",
            object="99%",
            confidence=0.99,
            state=VerificationState.SIMULATION,
            provenance=prov,
            is_simulation=True,
        )

        # Attempt verification with synthetic / simulation evidence
        synthetic_evidence = [
            EvidenceReference(
                source_type=SourceType.SIMULATION,
                snippet="Simulated run #42 report",
                metadata={"is_simulation": True},
            )
        ]

        res = verifier.evaluate_verification(claim, new_evidence=synthetic_evidence)
        assert not res.verified
        assert res.current_state == VerificationState.SIMULATION
        assert "Quarantined in SIMULATION state" in res.reasoning


# ============================================================================
# Suite 5: Edge Cases & Structural Resilience (TC-EDG)
# ============================================================================


class TestEdgeCasesAndResilience:
    """Test suite for edge cases, unicode, empty payloads, and schema validation."""

    def test_tc_edg_01_empty_and_whitespace_input(self):
        """TC-EDG-01: Empty or whitespace strings return empty extraction cleanly."""
        extractor = ExperienceExtractor()
        for text in ["", "   ", "\n\t  \n"]:
            req = ExtractionRequest(text=text)
            res = extractor.extract_claims(req)
            assert res.total_extracted == 0
            assert len(res.claims) == 0

    def test_tc_edg_02_unicode_and_symbols_in_claims(self):
        """TC-EDG-02: Unicode, math symbols, and emojis parse cleanly without corruption."""
        extractor = ExperienceExtractor()
        req = ExtractionRequest(
            text="E_field is proportional to \u03c0 * r^2. Formula \u2211(x) is \u2265 0.",
            source_type=SourceType.USER_INTERACTION,
            source_id="math_session",
        )
        res = extractor.extract_claims(req)
        assert res.total_extracted >= 1
        assert any("\u03c0" in c.object or "\u03c0" in c.subject for c in res.claims)

    def test_tc_edg_03_invalid_state_transition_blocking(self):
        """TC-EDG-03: can_transition correctly blocks prohibited state transitions."""
        # Superseded cannot transition back to active Verified
        allowed, reason = can_transition(
            from_state=VerificationState.SUPERSEDED,
            to_state=VerificationState.VERIFIED,
        )
        assert not allowed
        assert "SUPERSEDED claim cannot transition back" in reason
