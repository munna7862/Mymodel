"""Unit tests for SelfCritic auditor in nova.metacognition."""

import pytest
from nova.memory.thought_models import ThoughtEvidenceRef
from nova.metacognition.self_critic import (
    CounterargumentItem,
    CritiqueCategory,
    CritiqueIssue,
    CritiqueReport,
    CritiqueSeverity,
    CritiqueVerdict,
    EvidenceAssessment,
    SelfCritic,
    SelfCriticConfig,
)


@pytest.fixture
def critic():
    return SelfCritic()


@pytest.fixture
def sample_evidence():
    return [
        ThoughtEvidenceRef(
            source="memory://system_metrics/cpu",
            content="CPU utilization sustained at 94% between 14:00 and 14:15 UTC.",
            relevance_score=0.95,
            verified=True,
        ),
        ThoughtEvidenceRef(
            source="memory://logs/auth_service",
            content="Auth token renewal timeout triggered cascading worker pool starvation.",
            relevance_score=0.88,
            verified=True,
        ),
    ]


def test_empty_candidate_rejection(critic):
    """TC-CRITIC-EMPTY: Empty candidate is rejected immediately."""
    report = critic.critique("")
    assert report.verdict == CritiqueVerdict.REJECT
    assert report.adjusted_confidence == 0.0
    assert len(report.issues) == 1
    assert report.issues[0].category == CritiqueCategory.UNGROUNDED_PREMISE


def test_unsupported_assumption_detection(critic):
    """TC-CRITIC-01: Unsupported sweeping assumptions are detected and penalize confidence."""
    candidate = "Obviously all users love dark mode, so it is impossible to fail if we disable light mode."
    report = critic.critique(candidate, initial_confidence=0.85)

    assert report.unsupported_assumptions_count >= 1
    categories = [i.category for i in report.issues]
    assert CritiqueCategory.UNSUPPORTED_ASSUMPTION in categories
    assert report.adjusted_confidence < 0.85
    assert report.verdict in (CritiqueVerdict.NEEDS_REVISION, CritiqueVerdict.REJECT)


def test_evidence_strength_and_verification_scoring(critic, sample_evidence):
    """TC-CRITIC-02: Evidence strength is accurately evaluated."""
    # Well-grounded candidate with verified evidence
    candidate = "The latency spike was caused by CPU utilization peaking at 94%."
    report = critic.critique(candidate, initial_confidence=0.85, evidence_refs=sample_evidence)

    assert report.evidence_assessment.total_refs == 2
    assert report.evidence_assessment.verified_refs == 2
    assert report.evidence_assessment.strength_score > 0.8
    assert len(report.evidence_assessment.missing_citations) == 0


def test_unverified_evidence_penalty(critic):
    """TC-CRITIC-02B: Unverified evidence references reduce evidence score and trigger warnings."""
    unverified_evidence = [
        ThoughtEvidenceRef(
            source="unverified_blog",
            content="Someone claimed that restarting the node fixes everything.",
            relevance_score=0.5,
            verified=False,
        )
    ]
    candidate = "Restarting the node is the guaranteed resolution."
    report = critic.critique(candidate, initial_confidence=0.80, evidence_refs=unverified_evidence)

    assert report.evidence_assessment.verified_refs == 0
    assert len(report.evidence_assessment.missing_citations) == 1
    assert any(i.category == CritiqueCategory.WEAK_EVIDENCE for i in report.issues)
    assert report.adjusted_confidence < 0.80


def test_no_invented_verification_invariant(critic):
    """TC-CRITIC-08: Invariant - Critic never flips verified=False to True."""
    unverified_evidence = [
        ThoughtEvidenceRef(
            source="unverified_hearsay",
            content="Unsubstantiated assertion.",
            relevance_score=0.4,
            verified=False,
        )
    ]
    report = critic.critique("Hypothesis test", initial_confidence=0.7, evidence_refs=unverified_evidence)
    # The original ref must remain unverified
    assert unverified_evidence[0].verified is False
    assert report.evidence_assessment.verified_refs == 0


def test_circularity_detection_and_rejection(critic):
    """TC-CRITIC-05: Circular reasoning fixtures are detected and rejected/severely penalized."""
    circular_candidate = "The cache is fast because it is quick and its swift operation proves that it is fast."
    report = critic.critique(circular_candidate, initial_confidence=0.90)

    assert report.circularity_detected is True
    assert any(i.category == CritiqueCategory.CIRCULARITY for i in report.issues)
    assert report.adjusted_confidence <= 0.50
    assert report.verdict in (CritiqueVerdict.NEEDS_REVISION, CritiqueVerdict.REJECT)


def test_direct_contradiction_detection(critic):
    """TC-CRITIC-04: Logical contradictions trigger critical penalties."""
    contradictory_candidate = (
        "Allocating 16GB RAM is completely safe even though system memory is 8GB and causes crash."
    )
    report = critic.critique(contradictory_candidate, initial_confidence=0.90)

    assert any(i.category == CritiqueCategory.CONTRADICTION for i in report.issues)
    assert report.verdict in (CritiqueVerdict.NEEDS_REVISION, CritiqueVerdict.REJECT)


def test_context_contradiction_detection(critic):
    """TC-CRITIC-04B: Contradicting contextual constraints is flagged."""
    candidate = "We should overwrite file /etc/config.json with updated parameters."
    report = critic.critique(candidate, initial_confidence=0.85, context="The filesystem is strictly read-only.")

    assert any(i.category == CritiqueCategory.CONTRADICTION for i in report.issues)


def test_simulation_leakage_detection(critic):
    """TC-CRITIC-06: Unflagged simulation references in factual conclusions trigger SIMULATION_LEAKAGE."""
    sim_leaked_candidate = (
        "Production server is offline because in sandbox simulation scenario Alpha the server exploded."
    )
    # is_simulation is False by default
    report = critic.critique(sim_leaked_candidate, initial_confidence=0.85, is_simulation=False)

    assert report.simulation_leakage_detected is True
    assert any(i.category == CritiqueCategory.SIMULATION_LEAKAGE for i in report.issues)
    assert report.verdict == CritiqueVerdict.REJECT or report.adjusted_confidence <= 0.35


def test_simulation_with_proper_context(critic):
    """TC-CRITIC-07: Simulation candidate with explicit is_simulation=True and context passes boundary check."""
    sim_candidate = (
        "In simulated environment Scenario Alpha, the virtual test showed memory exhaustion."
    )
    report = critic.critique(
        sim_candidate,
        initial_confidence=0.85,
        is_simulation=True,
        simulation_context="Scenario Alpha Fault Injection",
    )

    assert report.simulation_leakage_detected is False
    assert not any(i.category == CritiqueCategory.SIMULATION_LEAKAGE for i in report.issues)


def test_counterargument_identification(critic):
    """TC-CRITIC-03: Counterarguments are identified for sweeping decisions."""
    candidate = "We should disable all caching mechanisms across the microservices."
    report = critic.critique(candidate, initial_confidence=0.80)

    assert len(report.counterarguments) > 0
    assert any("backward compatibility" in ca.counter_claim.lower() or "legacy" in ca.counter_claim.lower() for ca in report.counterarguments)
