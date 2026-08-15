"""Comprehensive hermetic unit tests for Autonomous Thought Engine & Structured Cycles."""

import asyncio
from datetime import datetime, timezone
import pytest
from pydantic import ValidationError

from nova.agent.thought_engine import CancellationToken, LoopDetector, ThoughtEngine
from nova.memory.models import MemoryItemCreate, MemoryType
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.memory.thought_models import (
    ThoughtConclusion,
    ThoughtCycleConfig,
    ThoughtEvidenceRef,
    ThoughtRecord,
    ThoughtStage,
    ThoughtStepResult,
    ThoughtTerminationReason,
)
from nova.model.mock import MockProvider
from nova.model.schemas import GenerationRequest


@pytest.fixture
def mock_model_provider() -> MockProvider:
    """Fixture providing a deterministic MockProvider for cognitive steps."""
    response_map = {
        "formulate a clear, direct, and structured hypothesis": (
            "Hypothesis: The service degradation was caused by unindexed database queries saturating the thread pool."
        ),
        "critique this hypothesis rigorously": (
            "Critique: The thread pool was indeed saturated, but network connection drops may have exacerbated it."
        ),
        "propose plausible alternative explanations": (
            "Alternatives: A misconfigured DNS resolver could have delayed external service dependencies."
        ),
        "synthesize the evidence": (
            "Evidence indicates local query queue saturation occurred prior to any network drops. Confidence: 0.90."
        ),
        "what is the single most critical unresolved question": (
            "What specific database queries generated the table scan locks?"
        ),
    }
    return MockProvider(
        model_name="mock-thought-model",
        default_response="Default mock step reasoning text.",
        response_mapping=response_map,
    )



# --- Category A: Structured Thought Cycle Flow & Step Transitions ---


@pytest.mark.asyncio
async def test_tc_thought_01_full_happy_path_cycle(mock_model_provider: MockProvider) -> None:
    """TC-THOUGHT-01: Full happy-path single-cycle exploration leading to structured conclusion."""
    engine = ThoughtEngine(
        provider=mock_model_provider,
        default_config=ThoughtCycleConfig(max_cycles=1),
    )

    record = await engine.execute("What caused the latency spike in service X?")

    assert record.seed_prompt == "What caused the latency spike in service X?"
    assert record.termination_reason == ThoughtTerminationReason.CONCLUDED
    assert record.total_cycles == 1
    assert record.conclusion is not None
    assert "Hypothesis:" in record.conclusion.summary or "unindexed database" in record.conclusion.summary
    assert record.conclusion.confidence == 0.90
    assert record.total_tokens_used > 0
    assert record.completed_at is not None

    # Verify chronological sequence of stages
    stages = [s.stage for s in record.steps]
    assert stages == [
        ThoughtStage.SEED,
        ThoughtStage.RETRIEVAL,
        ThoughtStage.HYPOTHESIS,
        ThoughtStage.SELF_CRITIQUE,
        ThoughtStage.ALTERNATIVES,
        ThoughtStage.EVIDENCE_ASSESSMENT,
        ThoughtStage.CONCLUSION,
    ]


@pytest.mark.asyncio
async def test_tc_thought_02_multi_cycle_hypothesis_refinement() -> None:
    """TC-THOUGHT-02: Multi-cycle exploration triggering NEXT_QUESTION on inconclusive assessment."""
    call_count = 0

    def progressive_generator(req: GenerationRequest) -> str:
        nonlocal call_count
        call_count += 1
        prompt_lower = req.prompt.lower()
        if "synthesize the evidence" in prompt_lower:
            if call_count < 8:
                return "Evidence is incomplete and ambiguous. Confidence: 0.50."
            return "Evidence now definitively proves root cause. Confidence: 0.95."
        if "what is the single most critical unresolved question" in prompt_lower:
            return "Which worker nodes were affected by the memory leak?"
        if "formulate a clear" in prompt_lower:
            return f"Hypothesis variation for cycle iteration {call_count}"
        return "Deterministic step reasoning."

    provider = MockProvider(custom_generator=progressive_generator)
    engine = ThoughtEngine(provider=provider, default_config=ThoughtCycleConfig(max_cycles=3))

    record = await engine.execute("Investigate intermittent node crashes")

    assert record.total_cycles >= 2
    assert record.conclusion is not None
    assert record.termination_reason == ThoughtTerminationReason.CONCLUDED


@pytest.mark.asyncio
async def test_tc_thought_03_stage_observer_callback(mock_model_provider: MockProvider) -> None:
    """TC-THOUGHT-03: Observer callback receives real-time stage execution traces."""
    observed_steps: list[ThoughtStepResult] = []

    async def stage_callback(step: ThoughtStepResult) -> None:
        observed_steps.append(step)

    engine = ThoughtEngine(provider=mock_model_provider)
    record = await engine.execute(
        seed_prompt="Analyze cache miss ratio anomaly",
        config=ThoughtCycleConfig(max_cycles=1),
        on_stage_callback=stage_callback,
    )

    assert len(observed_steps) == len(record.steps)
    assert observed_steps[0].stage == ThoughtStage.SEED
    assert observed_steps[-1].stage == ThoughtStage.CONCLUSION


@pytest.mark.asyncio
async def test_tc_thought_04_empty_seed_validation(mock_model_provider: MockProvider) -> None:
    """TC-THOUGHT-04: Empty or whitespace-only seed prompts raise ValueError."""
    engine = ThoughtEngine(provider=mock_model_provider)

    with pytest.raises(ValueError, match="cannot be empty"):
        await engine.execute("")

    with pytest.raises(ValueError, match="cannot be empty"):
        await engine.execute("   \n\t  ")


@pytest.mark.asyncio
async def test_tc_thought_05_retrieval_resilience(mock_model_provider: MockProvider) -> None:
    """TC-THOUGHT-05: Non-fatal retrieval errors are absorbed gracefully without crashing cycle."""
    store = SQLiteMemoryStore(db_url="sqlite+aiosqlite:///:memory:")
    # Note: store is uninitialized, so search will fail gracefully inside retrieval stage
    engine = ThoughtEngine(provider=mock_model_provider, memory_store=store)

    record = await engine.execute(
        seed_prompt="Test retrieval error resilience",
        config=ThoughtCycleConfig(max_cycles=1),
    )

    assert record.termination_reason == ThoughtTerminationReason.CONCLUDED
    assert any(s.stage == ThoughtStage.RETRIEVAL for s in record.steps)


# --- Category B: Budgets & Hard Circuit Breakers ---


@pytest.mark.asyncio
async def test_tc_budget_01_max_cycles_circuit_breaker() -> None:
    """TC-BUDGET-01: Engine terminates with MAX_CYCLES_EXCEEDED when inconclusive after max cycles."""
    count = 0

    def inconclusive_generator(req: GenerationRequest) -> str:
        nonlocal count
        prompt_lower = req.prompt.lower()
        if "synthesize the evidence" in prompt_lower:
            return "Evidence remains inconclusive. Confidence: 0.40."
        if "what is the single most critical unresolved question" in prompt_lower:
            count += 1
            return f"Unresolved question for cycle index {count}"
        if "formulate a clear" in prompt_lower:
            count += 1
            return f"Novel hypothesis distinct step {count}"
        return "Reasoning step."

    provider = MockProvider(custom_generator=inconclusive_generator)
    engine = ThoughtEngine(provider=provider)

    record = await engine.execute(
        seed_prompt="Why did the transaction fail?",
        config=ThoughtCycleConfig(max_cycles=2),
    )

    assert record.total_cycles == 2
    assert record.termination_reason == ThoughtTerminationReason.MAX_CYCLES_EXCEEDED
    assert record.conclusion is not None
    assert record.conclusion.confidence == 0.40


@pytest.mark.asyncio
async def test_tc_budget_02_token_budget_breaker() -> None:
    """TC-BUDGET-02: Global token ceiling trips circuit breaker immediately."""
    # Custom provider returning long verbose responses (high token count)
    verbose_text = "word " * 150
    provider = MockProvider(default_response=verbose_text)
    engine = ThoughtEngine(provider=provider)

    # Set tight token ceiling
    record = await engine.execute(
        seed_prompt="Explore complex architectural pattern",
        config=ThoughtCycleConfig(max_cycles=5, max_generated_tokens=200),
    )

    assert record.termination_reason == ThoughtTerminationReason.TOKEN_BUDGET_EXCEEDED
    assert record.total_tokens_used >= 200
    assert record.conclusion is not None
    assert "Token budget ceiling reached" in record.conclusion.unresolved_questions[0]


@pytest.mark.asyncio
async def test_tc_budget_03_wall_clock_timeout_breaker() -> None:
    """TC-BUDGET-03: Wall-clock timeout breaker aborts execution cleanly."""
    provider = MockProvider(simulated_latency_s=0.3)
    engine = ThoughtEngine(provider=provider)

    # Execution with 0.1s timeout should trip timeout handler
    record = await engine.execute(
        seed_prompt="Time-sensitive hypothesis exploration",
        config=ThoughtCycleConfig(max_cycles=5, timeout_seconds=0.1),
    )

    assert record.termination_reason == ThoughtTerminationReason.TIMEOUT
    assert record.conclusion is not None
    assert "timed out" in record.conclusion.unresolved_questions[0]


def test_tc_budget_04_invalid_config_rejections() -> None:
    """TC-BUDGET-04: Invalid budget configurations are rejected by Pydantic."""
    with pytest.raises(ValidationError):
        ThoughtCycleConfig(max_cycles=0)

    with pytest.raises(ValidationError):
        ThoughtCycleConfig(max_generated_tokens=50)

    with pytest.raises(ValidationError):
        ThoughtCycleConfig(timeout_seconds=-5.0)


# --- Category C: Stagnation & Loop Detection ---


def test_tc_loop_fingerprint_normalization() -> None:
    """TC-LOOP-02: State fingerprinting normalizes punctuation, whitespace, and capitalization."""
    detector = LoopDetector(window_size=3)
    t1 = "Database thread pool was saturated by unindexed queries."
    t2 = "   DATABASE, thread pool! was saturated by UNINDEXED queries... "

    fp1 = detector.compute_fingerprint(t1)
    fp2 = detector.compute_fingerprint(t2)

    assert fp1 == fp2


@pytest.mark.asyncio
async def test_tc_loop_01_repeated_hypothesis_loop_detection() -> None:
    """TC-LOOP-01: Repeated identical hypotheses trip loop detection circuit breaker."""
    def looping_generator(req: GenerationRequest) -> str:
        prompt_lower = req.prompt.lower()
        if "formulate a clear" in prompt_lower:
            # Returns exact same hypothesis every cycle
            return "Hypothesis: The redis cache cluster connection was dropped by firewall."
        if "synthesize the evidence" in prompt_lower:
            return "Confidence is moderate: 0.50."
        if "what is the single most critical unresolved question" in prompt_lower:
            return "What was the firewall rule ID?"
        return "Reasoning step."

    provider = MockProvider(custom_generator=looping_generator)
    engine = ThoughtEngine(provider=provider)

    record = await engine.execute(
        seed_prompt="Investigate firewall drops",
        config=ThoughtCycleConfig(max_cycles=5, loop_detection_window=3),
    )

    assert record.termination_reason == ThoughtTerminationReason.LOOP_DETECTED
    assert record.conclusion is not None
    assert "Repetitive reasoning loop detected" in record.conclusion.unresolved_questions[0]


@pytest.mark.asyncio
async def test_tc_loop_03_divergent_hypotheses_no_false_positives() -> None:
    """TC-LOOP-03: Progressively evolving hypotheses do not trigger false positive loop breaks."""
    cycle_counter = 0

    def divergent_generator(req: GenerationRequest) -> str:
        nonlocal cycle_counter
        prompt_lower = req.prompt.lower()
        if "formulate a clear" in prompt_lower:
            cycle_counter += 1
            return f"Hypothesis step {cycle_counter}: completely novel explanation {cycle_counter * 100}"
        if "synthesize the evidence" in prompt_lower:
            return "Confidence: 0.50." if cycle_counter < 3 else "Confidence: 0.90."
        if "what is the single most critical unresolved question" in prompt_lower:
            return f"Sub-question for cycle {cycle_counter + 1}"
        return "Standard reasoning text."

    provider = MockProvider(custom_generator=divergent_generator)
    engine = ThoughtEngine(provider=provider)

    record = await engine.execute(
        seed_prompt="Investigate multifaceted architecture",
        config=ThoughtCycleConfig(max_cycles=3),
    )

    assert record.termination_reason == ThoughtTerminationReason.CONCLUDED


# --- Category D: Asynchronous Cancellation & State Recovery ---


@pytest.mark.asyncio
async def test_tc_cancel_01_mid_cycle_cancellation() -> None:
    """TC-CANCEL-01: Mid-cycle cancellation safely stops execution and records CANCELLED state."""
    cancel_token = CancellationToken()

    def cancellable_generator(req: GenerationRequest) -> str:
        prompt_lower = req.prompt.lower()
        if "critique this hypothesis" in prompt_lower:
            # Trigger cancellation during critique stage
            cancel_token.cancel("User cancelled during self-critique")
        return "Hypothesis or critique response."

    provider = MockProvider(custom_generator=cancellable_generator)
    engine = ThoughtEngine(provider=provider)

    record = await engine.execute(
        seed_prompt="Cancellable exploration session",
        config=ThoughtCycleConfig(max_cycles=3),
        cancellation_token=cancel_token,
    )

    assert record.termination_reason == ThoughtTerminationReason.CANCELLED
    assert record.conclusion is not None
    assert "cancelled by caller" in record.conclusion.unresolved_questions[0]


@pytest.mark.asyncio
async def test_tc_cancel_02_pre_execution_cancellation(mock_model_provider: MockProvider) -> None:
    """TC-CANCEL-02: Pre-cancelled token aborts immediately before any model calls."""
    cancel_token = CancellationToken()
    cancel_token.cancel("Pre-cancelled by orchestrator")

    engine = ThoughtEngine(provider=mock_model_provider)
    record = await engine.execute(
        seed_prompt="Pre-cancelled test",
        cancellation_token=cancel_token,
    )

    assert record.termination_reason == ThoughtTerminationReason.CANCELLED
    assert record.total_tokens_used == 0


# --- Category E: Structured Persistence & Chain-of-Thought Isolation ---


def test_tc_persist_02_cot_scratchpad_isolation() -> None:
    """TC-PERSIST-02: to_durable_dict() exports only structured conclusion and strips raw CoT scratchpads."""
    record = ThoughtRecord(
        seed_prompt="Sample seed question",
        termination_reason=ThoughtTerminationReason.CONCLUDED,
        conclusion=ThoughtConclusion(
            summary="Clean synthesized answer.",
            confidence=0.88,
            evidence_refs=[
                ThoughtEvidenceRef(source="user", content="Verified fact 1", relevance_score=0.95),
            ],
        ),
        steps=[
            ThoughtStepResult(
                stage=ThoughtStage.HYPOTHESIS,
                cycle_index=1,
                prompt="Prompt text",
                output="Hypothesis text",
                tokens_used=120,
                timing_ms=50.0,
                raw_scratchpad="SUPER_SECRET_INTERNAL_COT_REASONING_DO_NOT_LEAK",
            ),
        ],
    )

    durable_data = record.to_durable_dict()

    assert durable_data["conclusion"]["summary"] == "Clean synthesized answer."
    assert len(durable_data["steps"]) == 1
    # Verify raw scratchpad is NOT present in exported steps
    assert "raw_scratchpad" not in durable_data["steps"][0]
    assert "SUPER_SECRET_INTERNAL_COT_REASONING_DO_NOT_LEAK" not in str(durable_data)


@pytest.mark.asyncio
async def test_tc_persist_03_sqlite_memory_store_integration(
    mock_model_provider: MockProvider,
) -> None:
    """TC-PERSIST-03: Persists structured conclusion to SQLite store without CoT contamination."""
    memory_store = SQLiteMemoryStore(db_url="sqlite+aiosqlite:///:memory:")
    await memory_store.initialize()

    # Pre-seed memory store with relevant factual record
    await memory_store.create(
        MemoryItemCreate(
            content="Database connection pool was exhausted at 14:02 UTC.",
            type=MemoryType.EPISODIC.value,
            importance=0.9,
            confidence=1.0,
            source_type="system_logs",
        )
    )

    engine = ThoughtEngine(
        provider=mock_model_provider,
        memory_store=memory_store,
        default_config=ThoughtCycleConfig(max_cycles=1, persist_conclusions=True),
    )

    record = await engine.execute("Analyze connection pool incident")

    assert record.termination_reason == ThoughtTerminationReason.CONCLUDED
    assert len(record.evidence) >= 1

    # Verify record was persisted in SQLite store
    stored_memories = await memory_store.query(search_query="Thought Conclusion", limit=10)
    assert len(stored_memories) >= 1
    conclusion_mem = stored_memories[0]
    assert conclusion_mem.type == MemoryType.REFLECTION.value
    assert "Thought Conclusion:" in conclusion_mem.content
    assert conclusion_mem.provenance["thought_record_id"] == record.id
    assert not conclusion_mem.is_simulation
    await memory_store.close()

