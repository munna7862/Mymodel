"""Unit and integration tests for Structured Refinement Pipeline in nova.metacognition."""

import asyncio
import pytest
from nova.memory.thought_models import ThoughtEvidenceRef
from nova.metacognition.refinement import (
    RefinedConclusionRecord,
    RefinementConfig,
    RefinementPipeline,
    RefinementStage,
    RefinementStatus,
    RefinementStepRecord,
)
from nova.metacognition.self_critic import CritiqueVerdict, SelfCritic


@pytest.fixture
def pipeline():
    return RefinementPipeline()


@pytest.fixture
def verified_evidence():
    return [
        ThoughtEvidenceRef(
            source="memory://db/config",
            content="Database connection pool size was set to 5 while concurrency hit 200.",
            relevance_score=0.92,
            verified=True,
        )
    ]


@pytest.mark.asyncio
async def test_happy_path_5_stage_refinement(pipeline, verified_evidence):
    """TC-REFINE-01: Full 5-stage refinement pipeline executes successfully."""
    steps_captured = []

    def on_step(step: RefinementStepRecord):
        steps_captured.append(step.stage)

    record = await pipeline.refine(
        seed_question="Why did the database connection fail?",
        initial_draft="The database connections were exhausted due to pool size limitation.",
        evidence_refs=verified_evidence,
        step_callback=on_step,
    )

    assert record.status == RefinementStatus.COMPLETED
    assert record.confidence >= 0.6
    assert len(record.evidence_refs) == 1
    assert RefinementStage.DRAFT in steps_captured
    assert RefinementStage.CRITIC in steps_captured
    assert RefinementStage.EVIDENCE_CHECK in steps_captured
    assert RefinementStage.FINAL in steps_captured


@pytest.mark.asyncio
async def test_flawed_draft_rectified_in_alternatives(pipeline, verified_evidence):
    """TC-REFINE-02: Circular/flawed draft triggers ALTERNATIVES and completes with grounded record."""
    circular_draft = "The system is slow because it is slow and its slowness proves it is slow."
    
    record = await pipeline.refine(
        seed_question="What caused the system slowdown?",
        initial_draft=circular_draft,
        evidence_refs=verified_evidence,
    )

    # Alternatives stage rectified the circularity using available evidence
    assert record.status == RefinementStatus.COMPLETED
    assert "slow because it is slow" not in record.final_conclusion
    assert record.iterations_count >= 1


@pytest.mark.asyncio
async def test_unverifiable_draft_rejection():
    """TC-REFINE-03: Candidate with zero evidence and unresolvable flaws is rejected or downgraded."""
    critic = SelfCritic()
    pipeline = RefinementPipeline(critic=critic, config=RefinementConfig(max_iterations=1))

    record = await pipeline.refine(
        seed_question="What is the ungrounded assertion?",
        initial_draft="Obviously all users love dark mode forever without a doubt.",
        evidence_refs=[],
    )

    # With no evidence and sweeping assumptions, confidence must be low and status reflected
    assert record.confidence < 0.6
    assert record.status in (RefinementStatus.REJECTED, RefinementStatus.MAX_ITERATIONS_REACHED)


@pytest.mark.asyncio
async def test_durable_record_sanitization_and_cot_isolation(pipeline, verified_evidence):
    """TC-REFINE-04: to_durable_record() isolates all internal CoT scratchpads."""
    record = await pipeline.refine(
        seed_question="Explain latency issue.",
        initial_draft="Connection pool saturation caused latency.",
        evidence_refs=verified_evidence,
    )

    durable_dict = record.to_durable_record()

    assert "record_id" in durable_dict
    assert "final_conclusion" in durable_dict
    assert "confidence" in durable_dict
    assert "evidence_refs" in durable_dict
    assert "scratchpad" not in durable_dict
    assert "chain_of_thought" not in durable_dict
    assert "internal_criticism" not in durable_dict


@pytest.mark.asyncio
async def test_max_iterations_budget_guard():
    """TC-BUDGET-01: Max iterations limit halts infinite refinement loops."""
    # Config with max_iterations=2
    pipeline = RefinementPipeline(config=RefinementConfig(max_iterations=2, min_confidence_threshold=0.99))

    record = await pipeline.refine(
        seed_question="Unresolvable paradox?",
        initial_draft="The paradox is valid because it is valid.",
        evidence_refs=[],
    )

    assert record.iterations_count <= 2
    assert record.status in (RefinementStatus.MAX_ITERATIONS_REACHED, RefinementStatus.REJECTED)


@pytest.mark.asyncio
async def test_max_token_budget_breaker():
    """TC-BUDGET-02: Cumulative token limit halts execution."""
    pipeline = RefinementPipeline(config=RefinementConfig(max_tokens=100))

    record = await pipeline.refine(
        seed_question="A very long exploration that quickly consumes tokens.",
        initial_draft="Draft hypothesis " * 20,
        evidence_refs=[],
    )

    assert record.status == RefinementStatus.TOKEN_BUDGET_EXCEEDED


@pytest.mark.asyncio
async def test_timeout_circuit_breaker():
    """TC-BUDGET-03: Timeout terminates long-running refinement cleanly."""
    pipeline = RefinementPipeline(config=RefinementConfig(timeout_seconds=0.01))

    def delayed_step(step: RefinementStepRecord):
        time.sleep(0.02)

    import time
    record = await pipeline.refine(
        seed_question="Timeout test prompt.",
        initial_draft="Draft statement.",
        step_callback=delayed_step,
    )

    assert record.status == RefinementStatus.TIMEOUT


@pytest.mark.asyncio
async def test_cancellation_token_handling(pipeline):
    """TC-CANCEL: Cancellation token cleanly stops pipeline."""
    class MockCancellationToken:
        is_cancelled = True

    record = await pipeline.refine(
        seed_question="Cancellation test.",
        cancellation_token=MockCancellationToken(),
    )

    assert record.status == RefinementStatus.CANCELLED
    assert record.confidence == 0.0


@pytest.mark.asyncio
async def test_empty_seed_validation(pipeline):
    """TC-ERROR: Empty seed question raises ValueError."""
    with pytest.raises(ValueError, match="seed_question cannot be empty"):
        await pipeline.refine(seed_question="")
