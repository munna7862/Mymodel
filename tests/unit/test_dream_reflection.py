"""Unit tests for Dream Reflection Consolidator (Sprint 10)."""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock

from nova.dreams.consolidator import (
    CandidateExplanation,
    ConsolidatorConfig,
    DreamReflectionConsolidator,
    DreamReflectionReport,
    ReflectionPattern,
)
from nova.dreams.simulator import (
    HypothesisCandidate,
    SimulationResult,
    SimulationStep,
)
from nova.model.schemas import GenerationResult, TokenUsage


def make_simulation_result(
    dream_id: str = "drm-test-001",
    scenario_title: str = "Quantum Cryptographic Sandbox",
    step_count: int = 3,
    terminated_early: bool = False,
    empty_steps: bool = False,
) -> SimulationResult:
    """Helper to create test SimulationResult objects."""
    if empty_steps:
        return SimulationResult(
            dream_id=dream_id,
            scenario_title=scenario_title,
            is_simulation=True,
            status="SIMULATION",
            steps=[],
            final_state={},
            insights=[],
            hypotheses=[],
        )

    steps = [
        SimulationStep(
            step_index=i,
            action=f"Perturb parameter {i+1}",
            hypothetical_observation=f"Observed state fluctuation in subsystem {i+1}",
            state_delta={f"subsystem_{i+1}_var": f"mutated_{i+1}"},
            tokens_used=50,
        )
        for i in range(step_count)
    ]
    final_state = {f"subsystem_{i+1}_var": f"mutated_{i+1}" for i in range(step_count)}
    insights = [f"Subsystem perturbation {i+1} completed cleanly" for i in range(step_count)]

    return SimulationResult(
        dream_id=dream_id,
        scenario_title=scenario_title,
        is_simulation=True,
        status="SIMULATION",
        steps=steps,
        final_state=final_state,
        insights=insights,
        hypotheses=[],
        total_tokens=150,
        execution_time_ms=45.2,
        terminated_early=terminated_early,
        termination_reason="Step timeout" if terminated_early else None,
    )


@pytest.mark.asyncio
async def test_reflection_happy_path() -> None:
    """TC-REFL-01: Informative simulation produces patterns, unresolved questions, explanations, and hypotheses."""
    sim = make_simulation_result()
    consolidator = DreamReflectionConsolidator()

    report = await consolidator.reflect_on_simulation(
        simulation=sim,
        parent_memory_refs=["mem-101", "mem-102"],
    )

    assert isinstance(report, DreamReflectionReport)
    assert report.dream_id == "drm-test-001"
    assert report.scenario_title == "Quantum Cryptographic Sandbox"
    assert len(report.patterns) >= 1
    assert len(report.unresolved_questions) >= 1
    assert len(report.candidate_explanations) >= 1
    assert 1 <= len(report.hypotheses) <= 3
    assert report.has_actionable_hypotheses is True
    assert len(report.reflection_summary) > 0


@pytest.mark.asyncio
async def test_dream_provenance_preservation() -> None:
    """TC-REFL-02: 100% generated hypotheses inherit dream_id, parent_memory_refs, and unverified status."""
    sim = make_simulation_result(dream_id="drm-prov-999")
    parent_refs = ["mem-alpha", "mem-beta"]
    consolidator = DreamReflectionConsolidator()

    report = await consolidator.reflect_on_simulation(
        simulation=sim,
        parent_memory_refs=parent_refs,
    )

    assert len(report.hypotheses) > 0
    for h in report.hypotheses:
        assert h.dream_id == "drm-prov-999"
        assert h.parent_memory_refs == parent_refs
        assert h.status == "HYPOTHESIS"
        assert h.source_type == "simulation"
        assert h.requires_verification is True
        assert h.confidence <= 0.50


@pytest.mark.asyncio
async def test_non_forcing_logic_on_empty_simulation() -> None:
    """TC-REFL-03: Consolidator does not force hypotheses when simulation is uninformative."""
    sim = make_simulation_result(empty_steps=True)
    consolidator = DreamReflectionConsolidator()

    report = await consolidator.reflect_on_simulation(simulation=sim)

    assert len(report.hypotheses) == 0
    assert report.has_actionable_hypotheses is False
    assert len(report.patterns) == 0


@pytest.mark.asyncio
async def test_hypothesis_generation_budget_ceiling() -> None:
    """TC-REFL-04: Number of hypotheses respects configured max_hypotheses limit."""
    sim = make_simulation_result(step_count=5)
    config = ConsolidatorConfig(max_hypotheses=2)
    consolidator = DreamReflectionConsolidator(config=config)

    report = await consolidator.reflect_on_simulation(simulation=sim)

    assert len(report.hypotheses) <= 2


@pytest.mark.asyncio
async def test_candidate_explanations_synthesis() -> None:
    """TC-REFL-05: Explanations are synthesized for unresolved questions with explicit assumptions."""
    sim = make_simulation_result(terminated_early=True)
    consolidator = DreamReflectionConsolidator()

    report = await consolidator.reflect_on_simulation(simulation=sim)

    assert len(report.candidate_explanations) > 0
    for exp in report.candidate_explanations:
        assert isinstance(exp, CandidateExplanation)
        assert len(exp.question) > 0
        assert len(exp.explanation) > 0
        assert len(exp.assumptions) > 0
        assert exp.confidence <= 0.50


@pytest.mark.asyncio
async def test_provider_synthesis_and_resilience_fallback() -> None:
    """TC-REFL-06: ModelProvider is utilized when available, and falls back gracefully upon failure."""
    sim = make_simulation_result()

    # Success case with mock provider
    mock_provider = MagicMock()
    mock_provider.generate = AsyncMock(
        return_value=GenerationResult(
            text="Simulated counterfactual indicates subsystem resilience under boundary conditions.",
            model_name="test-model",
            usage=TokenUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150),
        )
    )

    consolidator = DreamReflectionConsolidator(provider=mock_provider)
    report = await consolidator.reflect_on_simulation(
        simulation=sim,
        parent_memory_refs=["mem-1"],
    )

    assert report.has_actionable_hypotheses is True
    assert len(report.hypotheses) == 1
    assert "Simulated counterfactual indicates" in report.hypotheses[0].statement

    # Failure case fallback
    failing_provider = MagicMock()
    failing_provider.generate = AsyncMock(side_effect=RuntimeError("Provider connection reset"))

    failing_consolidator = DreamReflectionConsolidator(provider=failing_provider)
    fallback_report = await failing_consolidator.reflect_on_simulation(
        simulation=sim,
        parent_memory_refs=["mem-1"],
    )

    assert fallback_report.has_actionable_hypotheses is True
    assert len(fallback_report.hypotheses) >= 1
    assert fallback_report.hypotheses[0].dream_id == sim.dream_id


def test_reject_verified_status_in_dream_hypothesis() -> None:
    """TC-REFL-07 & Anti-Contamination: HypothesisCandidate forbids status='VERIFIED'."""
    with pytest.raises(ValueError, match="HypothesisCandidate cannot have status='VERIFIED'"):
        HypothesisCandidate(
            dream_id="drm-fake",
            statement="Fake verified dream insight",
            status="VERIFIED",
        )
