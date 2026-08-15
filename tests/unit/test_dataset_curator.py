"""Unit tests for training dataset curator, provenance tracking, quality gate, and protected splits."""

import json
from pathlib import Path
import pytest
from uuid import UUID

from nova.learning.schemas import EvidenceReference, SourceType, VerificationState
from nova.training.candidate_collector import (
    CandidateCollector,
    CandidateSample,
    EligibleSource,
    ProvenanceRecord,
)
from nova.training.dataset import (
    CuratedDataset,
    DatasetCurator,
    DatasetManifest,
    DatasetSplit,
    Deduplicator,
    MixtureGovernor,
)
from nova.training.quality_gate import (
    GateResult,
    QualityGate,
    QualityRejectionCode,
    QualityScoreBreakdown,
)


@pytest.fixture
def collector() -> CandidateCollector:
    return CandidateCollector()


@pytest.fixture
def quality_gate() -> QualityGate:
    return QualityGate()


@pytest.fixture
def deduplicator() -> Deduplicator:
    return Deduplicator(near_duplicate_threshold=0.92)


@pytest.fixture
def mixture_governor() -> MixtureGovernor:
    return MixtureGovernor(max_synthetic_ratio=0.20)


@pytest.fixture
def curator() -> DatasetCurator:
    return DatasetCurator()


# ============================================================================
# Category A: Candidate Collection & Provenance Verification
# ============================================================================


def test_tc_collect_01_verified_correction_happy_path(collector: CandidateCollector) -> None:
    """TC-COLLECT-01: Collect verified correction with complete provenance."""
    sample = collector.collect_verified_correction(
        user_prompt="What is the capital of Australia?",
        corrected_response="The capital of Australia is Canberra.",
        source_id="correction_session_101",
        actor="user_admin",
    )

    assert sample.source_type == EligibleSource.VERIFIED_CORRECTION
    assert sample.domain == "corrections"
    assert sample.verification_state == VerificationState.VERIFIED
    assert sample.confidence == 1.0
    assert not sample.is_synthetic
    assert sample.provenance.source_id == "correction_session_101"
    assert sample.provenance.actor == "user_admin"
    assert len(sample.provenance.lineage_hash) == 64


def test_tc_collect_02_validated_tool_trace(collector: CandidateCollector) -> None:
    """TC-COLLECT-02: Collect validated tool execution trace."""
    sample = collector.collect_tool_trace(
        tool_name="sqlite_query",
        arguments={"query": "SELECT count(*) FROM memories;"},
        output={"count": 42},
        source_id="trace_001",
        status="success",
    )

    assert sample.source_type == EligibleSource.TOOL_TRACE
    assert sample.domain == "tools"
    assert sample.verification_state == VerificationState.VERIFIED
    assert len(sample.evidence) == 1
    assert sample.evidence[0].source_type == SourceType.LOCAL_TOOL
    assert "sqlite_query" in sample.input_text
    assert '"count": 42' in sample.target_text


def test_tc_collect_03_structured_reasoning_conclusion(collector: CandidateCollector) -> None:
    """TC-COLLECT-03: Collect structured reasoning conclusion with evidence."""
    evidence = [
        EvidenceReference(
            source_type=SourceType.EXTERNAL_SOURCE,
            snippet="Standard physics: water boils at 100C at 1 atm.",
            confidence=1.0,
        )
    ]
    sample = collector.collect_reasoning_conclusion(
        premise="Under standard atmospheric pressure, what is the boiling point of pure water?",
        conclusion="Under 1 atm pressure, pure water boils at 100 degrees Celsius.",
        verification_state=VerificationState.VERIFIED,
        confidence=0.98,
        source_id="reasoning_run_55",
        evidence=evidence,
    )

    assert sample.source_type == EligibleSource.REASONING_CONCLUSION
    assert sample.domain == "reasoning"
    assert sample.verification_state == VerificationState.VERIFIED
    assert sample.confidence == 0.98
    assert len(sample.evidence) == 1


def test_tc_collect_04_simulation_reflection_with_label(collector: CandidateCollector) -> None:
    """TC-COLLECT-04: Simulation reflection with explicit label is accepted."""
    sample = collector.collect_simulation_reflection(
        scenario="Simulating database failover under high concurrent write load.",
        reflection="Connection pooling gracefully redirected writes to replica with zero data loss.",
        simulation_label="db_failover_v1",
        source_id="sim_run_99",
        is_simulation=True,
    )

    assert sample.source_type == EligibleSource.SIMULATION_REFLECTION
    assert sample.is_synthetic is True
    assert sample.verification_state == VerificationState.SIMULATION
    assert sample.provenance.is_simulation is True
    assert sample.provenance.simulation_label == "db_failover_v1"


def test_tc_collect_05_simulation_reflection_missing_label(collector: CandidateCollector) -> None:
    """TC-COLLECT-05: Simulation reflection lacking explicit label is rejected."""
    with pytest.raises(ValueError, match="Simulation reflections MUST have is_simulation=True and a non-empty simulation_label"):
        collector.collect_simulation_reflection(
            scenario="Hypothetical scenario.",
            reflection="Reflection text.",
            simulation_label="",  # Missing label
            source_id="sim_run_100",
            is_simulation=True,
        )


def test_tc_collect_06_raw_cot_stripping(collector: CandidateCollector) -> None:
    """TC-COLLECT-06: Raw chain-of-thought scratchpad tags are stripped from output."""
    raw_response = (
        "<thought>Let me check my internal memory... The answer is 42.</thought>"
        "The calculated result is 42."
    )
    sample = collector.collect_verified_correction(
        user_prompt="Compute the result.",
        corrected_response=raw_response,
        source_id="corr_cot_1",
    )

    assert "<thought>" not in sample.target_text
    assert "</thought>" not in sample.target_text
    assert sample.target_text == "The calculated result is 42."
    assert "strip_raw_cot" in sample.provenance.transformations


def test_tc_collect_07_failed_tool_trace_rejected(collector: CandidateCollector) -> None:
    """TC-COLLECT-07: Failed tool execution trace is rejected."""
    with pytest.raises(ValueError, match="Cannot collect failed tool execution trace"):
        collector.collect_tool_trace(
            tool_name="failing_tool",
            arguments={},
            output="Error: connection refused",
            source_id="trace_err",
            status="failed",
        )


def test_tc_collect_08_provenance_lineage_hash_integrity(collector: CandidateCollector) -> None:
    """TC-COLLECT-08: Lineage hash is deterministic and content-sensitive."""
    sample_a = collector.collect_verified_correction(
        user_prompt="Hello", corrected_response="Hi there!", source_id="src_1"
    )
    sample_b = collector.collect_verified_correction(
        user_prompt="Hello", corrected_response="Hi there!", source_id="src_1"
    )
    sample_c = collector.collect_verified_correction(
        user_prompt="Hello", corrected_response="Different response", source_id="src_1"
    )

    assert sample_a.provenance.lineage_hash == sample_b.provenance.lineage_hash
    assert sample_a.provenance.lineage_hash != sample_c.provenance.lineage_hash


# ============================================================================
# Category B: Privacy & Quality Gate
# ============================================================================


def test_tc_gate_01_secret_redaction(collector: CandidateCollector, quality_gate: QualityGate) -> None:
    """TC-GATE-01: Secrets (API keys, tokens) are detected and redacted."""
    sample = collector.collect_verified_correction(
        user_prompt="How do I connect?",
        corrected_response="Use your api key sk-1234567890abcdef1234567890 and Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0 to connect.",
        source_id="secret_leak_test",
    )

    result = quality_gate.evaluate(sample)
    assert result.passed is True
    assert result.scrubbed_sample is not None
    assert "sk-1234567890abcdef1234567890" not in result.scrubbed_sample.target_text
    assert "[REDACTED_OPENAI_API_KEY]" in result.scrubbed_sample.target_text
    assert "privacy_scrubbed" in result.scrubbed_sample.provenance.transformations


def test_tc_gate_02_pii_redaction(collector: CandidateCollector, quality_gate: QualityGate) -> None:
    """TC-GATE-02: PII (email, SSN) is detected and redacted."""
    sample = collector.collect_verified_correction(
        user_prompt="Send feedback to author.",
        corrected_response="You can contact the administrator at admin.support@corp-domain.com for questions.",
        source_id="pii_leak_test",
    )

    result = quality_gate.evaluate(sample)
    assert result.passed is True
    assert result.scrubbed_sample is not None
    assert "admin.support@corp-domain.com" not in result.scrubbed_sample.target_text
    assert "[REDACTED_EMAIL]" in result.scrubbed_sample.target_text


def test_tc_gate_03_missing_provenance_rejection(collector: CandidateCollector, quality_gate: QualityGate) -> None:
    """TC-GATE-03: Candidate with empty provenance source_id is rejected."""
    sample = collector.collect_verified_correction(
        user_prompt="Valid prompt",
        corrected_response="Valid response.",
        source_id="test_id",
    )
    # Tamper with provenance to simulate corrupted state
    corrupted_provenance = sample.provenance.model_copy(update={"source_id": ""})
    # Bypass pydantic validation using model_construct
    tampered_sample = CandidateSample.model_construct(
        sample_id=sample.sample_id,
        input_text=sample.input_text,
        target_text=sample.target_text,
        domain=sample.domain,
        source_type=sample.source_type,
        is_synthetic=sample.is_synthetic,
        provenance=corrupted_provenance,
        evidence=sample.evidence,
        verification_state=sample.verification_state,
        confidence=sample.confidence,
        created_at=sample.created_at,
        metadata={},
    )

    result = quality_gate.evaluate(tampered_sample)
    assert result.passed is False
    assert QualityRejectionCode.PROVENANCE_MISSING in result.rejection_reasons


def test_tc_gate_04_quality_scoring_happy_path(collector: CandidateCollector, quality_gate: QualityGate) -> None:
    """TC-GATE-04: High-quality sample passes gate with score >= 0.70."""
    sample = collector.collect_verified_correction(
        user_prompt="Explain the purpose of transaction isolation levels in relational databases.",
        corrected_response="Transaction isolation levels define the degree to which database modifications made by one transaction are visible to concurrent transactions, preventing anomalies such as dirty reads, non-repeatable reads, and phantom reads.",
        source_id="db_qa_1",
    )

    result = quality_gate.evaluate(sample)
    assert result.passed is True
    assert result.quality_score >= 0.70
    assert result.breakdown.diversity_score > 0.40
    assert result.breakdown.epistemic_score == 1.0


def test_tc_gate_05_repetitive_gibberish_rejection(collector: CandidateCollector, quality_gate: QualityGate) -> None:
    """TC-GATE-05: Repetitive text fails quality scoring."""
    gibberish = "word word word word word word word word word word word word word word word."
    sample = collector.collect_verified_correction(
        user_prompt="test",
        corrected_response=gibberish,
        source_id="gibberish_test",
    )

    result = quality_gate.evaluate(sample)
    assert result.passed is False
    assert (
        QualityRejectionCode.REPETITIVE_CONTENT in result.rejection_reasons
        or QualityRejectionCode.LOW_QUALITY_SCORE in result.rejection_reasons
    )


def test_tc_gate_06_high_confidence_unverified_rejection(collector: CandidateCollector, quality_gate: QualityGate) -> None:
    """TC-GATE-06: High confidence with UNKNOWN state and 0 evidence is rejected."""
    sample = collector.collect_reasoning_conclusion(
        premise="Will it rain on Mars tomorrow?",
        conclusion="There will be a heavy thunderstorm on Mars.",
        verification_state=VerificationState.UNKNOWN,
        confidence=0.95,  # High confidence but unverified!
        source_id="unverified_high_conf",
        evidence=[],
    )

    result = quality_gate.evaluate(sample)
    assert result.passed is False
    assert QualityRejectionCode.HIGH_CONFIDENCE_UNVERIFIED in result.rejection_reasons


def test_tc_gate_07_contradicted_claim_rejection(collector: CandidateCollector, quality_gate: QualityGate) -> None:
    """TC-GATE-07: Contradicted claim is rejected unconditionally."""
    sample = collector.collect_reasoning_conclusion(
        premise="Is the Earth flat?",
        conclusion="Yes, the Earth is completely flat.",
        verification_state=VerificationState.CONTRADICTED,
        confidence=0.10,
        source_id="flat_earth_refuted",
        evidence=[],
    )

    result = quality_gate.evaluate(sample)
    assert result.passed is False
    assert QualityRejectionCode.CONTRADICTED_CLAIM in result.rejection_reasons


def test_tc_gate_08_fully_verified_claim_passes(collector: CandidateCollector, quality_gate: QualityGate) -> None:
    """TC-GATE-08: Fully verified claim with evidence passes factuality policy."""
    evidence = [
        EvidenceReference(
            source_type=SourceType.EXTERNAL_SOURCE,
            snippet="NASA orbital telemetry confirms spherical geoid earth geometry.",
            confidence=1.0,
        )
    ]
    sample = collector.collect_reasoning_conclusion(
        premise="What is the geometric shape of planet Earth?",
        conclusion="Planet Earth is an oblate spheroid, flattened slightly at the poles and bulging at the equator.",
        verification_state=VerificationState.VERIFIED,
        confidence=0.99,
        source_id="earth_shape_verified",
        evidence=evidence,
    )

    result = quality_gate.evaluate(sample)
    assert result.passed is True
    assert result.quality_score >= 0.80


# ============================================================================
# Category C: Deduplication & Mixture Governor
# ============================================================================


def test_tc_dedup_01_exact_duplicate_detection(collector: CandidateCollector, deduplicator: Deduplicator) -> None:
    """TC-DEDUP-01: Exact duplicates are filtered out."""
    s1 = collector.collect_verified_correction("What is Python?", "Python is a high-level programming language.", "src_1")
    s2 = collector.collect_verified_correction("What is Python?", "Python is a high-level programming language.", "src_2")

    retained, duplicates = deduplicator.filter_duplicates([s1, s2])
    assert len(retained) == 1
    assert len(duplicates) == 1
    assert duplicates[0].sample_id == s2.sample_id


def test_tc_dedup_02_near_duplicate_detection(collector: CandidateCollector, deduplicator: Deduplicator) -> None:
    """TC-DEDUP-02: Near-duplicates exceeding 0.92 threshold are filtered out."""
    s1 = collector.collect_verified_correction(
        "Explain transaction isolation.",
        "Transaction isolation levels prevent concurrent data modification anomalies in databases.",
        "src_1",
    )
    s2 = collector.collect_verified_correction(
        "Explain transaction isolation.",
        "Transaction isolation levels prevent concurrent data modification anomalies in database.",  # tiny variation
        "src_2",
    )

    sim = deduplicator.compute_similarity(s1, s2)
    assert sim >= 0.92

    retained, duplicates = deduplicator.filter_duplicates([s1, s2])
    assert len(retained) == 1
    assert len(duplicates) == 1


def test_tc_dedup_03_distinct_samples_retained(collector: CandidateCollector, deduplicator: Deduplicator) -> None:
    """TC-DEDUP-03: Semantically distinct samples are all retained."""
    s1 = collector.collect_verified_correction("Query A", "Answer about quantum computing.", "src_1")
    s2 = collector.collect_verified_correction("Query B", "Answer about culinary baking techniques.", "src_2")

    retained, duplicates = deduplicator.filter_duplicates([s1, s2])
    assert len(retained) == 2
    assert len(duplicates) == 0


def test_tc_gov_01_synthetic_cap_compliance(collector: CandidateCollector, mixture_governor: MixtureGovernor) -> None:
    """TC-GOV-01: Mixture with <= 20% synthetic data retains all valid samples."""
    samples = []
    # 8 organic samples
    for i in range(8):
        samples.append(
            collector.collect_verified_correction(f"Organic query {i}", f"Organic answer {i}.", f"org_{i}")
        )
    # 2 synthetic samples (2 / 10 = 20%)
    for i in range(2):
        samples.append(
            collector.collect_simulation_reflection(f"Sim scenario {i}", f"Sim reflection {i}.", f"sim_label_{i}", f"sim_{i}")
        )

    governed, report = mixture_governor.govern_mixture(samples)
    assert len(governed) == 10
    assert report["organic_count"] == 8
    assert report["synthetic_count"] == 2
    assert report["synthetic_ratio"] == 0.20
    assert report["synthetic_pruned"] == 0


def test_tc_gov_02_synthetic_cap_overflow_pruned(collector: CandidateCollector, mixture_governor: MixtureGovernor) -> None:
    """TC-GOV-02: Mixture with > 20% synthetic data is pruned to maintain <= 20% cap."""
    samples = []
    # 8 organic samples
    for i in range(8):
        samples.append(
            collector.collect_verified_correction(f"Organic query {i}", f"Organic answer {i}.", f"org_{i}")
        )
    # 10 synthetic samples (10 / 18 = 55.5% > 20%)
    for i in range(10):
        samples.append(
            collector.collect_simulation_reflection(f"Sim scenario {i}", f"Sim reflection {i}.", f"sim_label_{i}", f"sim_{i}")
        )

    governed, report = mixture_governor.govern_mixture(samples)
    # For 8 organic, max synthetic allowed is int(8 * 0.2 / 0.8) = 2. Total = 10.
    assert len(governed) == 10
    assert report["organic_count"] == 8
    assert report["synthetic_count"] == 2
    assert report["synthetic_pruned"] == 8
    assert report["synthetic_ratio"] <= 0.20


def test_tc_gov_03_zero_organic_rejects_synthetic(collector: CandidateCollector, mixture_governor: MixtureGovernor) -> None:
    """TC-GOV-03: Zero organic samples causes synthetic samples to be rejected."""
    samples = [
        collector.collect_simulation_reflection("Sim scenario", "Sim reflection.", "sim_label", "sim_1")
    ]

    governed, report = mixture_governor.govern_mixture(samples)
    assert len(governed) == 0
    assert report["synthetic_pruned"] == 1


# ============================================================================
# Category D: Protected Dataset Splits & Manifest Reproducibility
# ============================================================================


def test_tc_split_01_deterministic_split_partitioning(curator: DatasetCurator, collector: CandidateCollector) -> None:
    """TC-SPLIT-01: Curates and deterministically splits dataset into train, validation, test."""
    topics = [
        ("What is quantum entanglement?", "Quantum entanglement is a physical phenomenon where pairs of particles interact such that the state of each cannot be described independently."),
        ("How does photosynthesis work?", "Photosynthesis converts light energy, usually from the sun, into chemical energy in green plants and algae."),
        ("Explain database ACID properties.", "ACID stands for atomicity, consistency, isolation, and durability, ensuring database reliability."),
        ("What is the capital of Japan?", "The capital of Japan is Tokyo, a major global metropolitan center."),
        ("How do neural networks learn?", "Neural networks adjust internal synaptic weights through backpropagation and gradient descent optimization."),
        ("What is the theory of relativity?", "Einstein's theory of general relativity describes gravity as the curvature of spacetime caused by mass and energy."),
        ("Explain TCP handshake mechanism.", "The TCP three-way handshake uses SYN, SYN-ACK, and ACK packets to establish a reliable connection."),
        ("What is cellular respiration?", "Cellular respiration breaks down glucose to produce adenosine triphosphate (ATP) in biological cells."),
        ("How do compiler optimizations work?", "Compilers perform dead code elimination, loop unrolling, and register allocation to improve binary efficiency."),
        ("Explain plate tectonics theory.", "Plate tectonics explains the large-scale motion of Earth's lithospheric plates over geological time."),
        ("What is asymmetric cryptography?", "Asymmetric cryptography utilizes public and private key pairs to encrypt data and generate digital signatures."),
        ("How do solar panels generate electricity?", "Photovoltaic cells absorb photons and release electrons to create an electrical current."),
        ("What is the double-slit experiment?", "The double-slit experiment demonstrates wave-particle duality in quantum mechanics."),
        ("Explain garbage collection in memory management.", "Garbage collection automatically reclaims heap memory allocated to objects no longer referenced by a program."),
        ("How do vaccine immunizations work?", "Vaccines introduce antigens to stimulate antibody production without causing the actual disease."),
        ("What is the Doppler effect?", "The Doppler effect is the change in frequency or wavelength of a wave in relation to an observer moving relative to the wave source."),
        ("Explain raft consensus algorithm.", "Raft is a consensus algorithm designed for fault-tolerant distributed state machine replication."),
        ("What is the citric acid cycle?", "The Krebs cycle is a series of chemical reactions used by aerobic organisms to generate energy through acetyl-CoA oxidation."),
        ("How do jet engines generate thrust?", "Jet engines compress air, mix it with fuel, ignite the mixture, and expel exhaust gases at high velocity."),
        ("Explain event-driven architecture.", "Event-driven architecture decouples software components that communicate asynchronously by producing and consuming events."),
    ]
    candidates = []
    for i, (q, a) in enumerate(topics):
        candidates.append(
            collector.collect_verified_correction(
                user_prompt=q,
                corrected_response=a,
                source_id=f"distinct_src_{i}",
            )
        )

    dataset = curator.curate(candidates, train_ratio=0.80, val_ratio=0.10, test_ratio=0.10, seed=42)

    assert dataset.manifest.total_samples == 20
    assert dataset.manifest.split_counts["train"] == 16
    assert dataset.manifest.split_counts["validation"] == 2
    assert dataset.manifest.split_counts["test"] == 2
    assert len(dataset.get_training_samples()) == 16
    assert len(dataset.get_validation_samples()) == 2
    assert len(dataset.get_test_samples()) == 2


def test_tc_split_02_protected_evaluation_split_isolation(curator: DatasetCurator, collector: CandidateCollector) -> None:
    """TC-SPLIT-02: Validation and test sets are protected and excluded from get_training_samples()."""
    topics = [
        ("Query alpha regarding astrophysics.", "Answer detailing stellar nucleosynthesis."),
        ("Query beta regarding microeconomics.", "Answer discussing price elasticity of demand."),
        ("Query gamma regarding inorganic chemistry.", "Answer explaining coordination complexes."),
        ("Query delta regarding operating systems.", "Answer covering virtual memory paging."),
        ("Query epsilon regarding genetics.", "Answer explaining CRISPR gene editing."),
        ("Query zeta regarding metallurgy.", "Answer discussing crystal lattice structures in steel."),
        ("Query eta regarding linguistics.", "Answer analyzing Chomsky's universal grammar."),
        ("Query theta regarding graph theory.", "Answer discussing Dijkstra's shortest path algorithm."),
        ("Query iota regarding fluid dynamics.", "Answer explaining Navier-Stokes equations."),
        ("Query kappa regarding classical music.", "Answer analyzing sonata allegro musical form."),
    ]
    candidates = []
    for i, (q, a) in enumerate(topics):
        candidates.append(
            collector.collect_verified_correction(
                user_prompt=q,
                corrected_response=a,
                source_id=f"iso_src_{i}",
            )
        )

    dataset = curator.curate(candidates, train_ratio=0.80, val_ratio=0.10, test_ratio=0.10, seed=42)

    train_ids = {s.sample_id for s in dataset.get_training_samples()}
    val_ids = {s.sample_id for s in dataset.get_validation_samples()}
    test_ids = {s.sample_id for s in dataset.get_test_samples()}

    # Zero overlap between train and validation/test
    assert train_ids.isdisjoint(val_ids)
    assert train_ids.isdisjoint(test_ids)
    assert val_ids.isdisjoint(test_ids)
    assert dataset.manifest.is_protected["validation"] is True
    assert dataset.manifest.is_protected["test"] is True
    assert dataset.manifest.is_protected["train"] is False


def test_tc_split_03_manifest_reproducibility_checksum(curator: DatasetCurator, collector: CandidateCollector) -> None:
    """TC-SPLIT-03: Identical seed and candidates produce bit-exact identical manifest and checksum."""
    def build_samples() -> list:
        return [
            collector.collect_verified_correction(
                f"Reproducibility test query {i} with high quality phrasing.",
                f"Reproducibility test response {i} verifying determinism.",
                f"rep_src_{i}",
            )
            for i in range(12)
        ]

    dataset_1 = curator.curate(build_samples(), seed=1337)
    dataset_2 = curator.curate(build_samples(), seed=1337)

    assert dataset_1.manifest.dataset_checksum == dataset_2.manifest.dataset_checksum
    assert dataset_1.manifest.sample_hashes == dataset_2.manifest.sample_hashes


def test_tc_split_04_save_manifest_json(curator: DatasetCurator, collector: CandidateCollector, tmp_path: Path) -> None:
    """TC-SPLIT-04: Manifest can be saved to disk and loaded as valid JSON."""
    candidates = [
        collector.collect_verified_correction(
            "What is ACID in databases?",
            "ACID stands for Atomicity, Consistency, Isolation, and Durability.",
            "acid_qa",
        )
    ]
    dataset = curator.curate(candidates, train_ratio=1.0, val_ratio=0.0, test_ratio=0.0, seed=42)

    manifest_file = tmp_path / "manifest.json"
    dataset.save_manifest(manifest_file)

    assert manifest_file.exists()
    data = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert data["version"] == "1.0.0"
    assert data["total_samples"] == 1
    assert "dataset_checksum" in data
