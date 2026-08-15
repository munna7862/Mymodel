"""Unit tests for Bounded Counterfactual Simulator and Hypothesis Extraction."""

from __future__ import annotations

import pytest

from nova.dreams.generator import DreamScenario
from nova.dreams.simulator import (
    BoundedSimulator,
    HypothesisCandidate,
    SimulationConfig,
    SimulationResult,
    SimulationStep,
)
from nova.model.mock import MockProvider


@pytest.fixture
def sample_scenario():
    """Create a sample DreamScenario for simulation testing."""
    return DreamScenario(
        title="Decentralized Dynamic Consensus",
        premise="Suppose validator weight dynamically decays per block unless refreshed.",
        exploration_goals=["Evaluate fork rates", "Measure liveness"],
        parent_memory_refs=["mem-consensus-01"],
        novelty_seed="Decaying validator weights",
        is_simulation=True,
        status="SIMULATION",
        tokens_used=150,
    )


@pytest.mark.asyncio
async def test_bounded_simulation_run_happy_path(sample_scenario: DreamScenario):
    """TC-SIM-01: Step-bounded simulation execution within configured max_steps."""
    simulator = BoundedSimulator()
    config = SimulationConfig(max_steps=3, max_tokens=1500)

    result: SimulationResult = await simulator.run_simulation(
        scenario=sample_scenario,
        initial_state={"total_validators": 100, "active_weight": 1.0},
        config_override=config,
    )

    assert result.is_simulation is True
    assert result.status == "SIMULATION"
    assert result.dream_id == sample_scenario.dream_id
    assert len(result.steps) == 3
    assert result.total_tokens > 0
    assert result.execution_time_ms >= 0.0
    assert len(result.hypotheses) > 0

    hyp = result.hypotheses[0]
    assert isinstance(hyp, HypothesisCandidate)
    assert hyp.status == "HYPOTHESIS"
    assert hyp.source_type == "simulation"
    assert hyp.requires_verification is True
    assert hyp.parent_memory_refs == sample_scenario.parent_memory_refs


@pytest.mark.asyncio
async def test_simulation_with_mock_provider(sample_scenario: DreamScenario):
    """TC-SIM-01: Simulation with MockModelProvider."""
    mock_provider = MockProvider(default_response="Simulated step output: validator weight decayed by 5%.")
    simulator = BoundedSimulator(provider=mock_provider)
    config = SimulationConfig(max_steps=2)

    result = await simulator.run_simulation(scenario=sample_scenario, config_override=config)
    assert len(result.steps) == 2
    assert "validator weight decayed" in result.steps[0].hypothetical_observation


@pytest.mark.asyncio
async def test_simulation_timeout_circuit_breaker(sample_scenario: DreamScenario):
    """TC-SIM-02: Simulation terminates early when timeout limit is breached."""
    # Extremely tight timeout to trigger circuit breaker
    config = SimulationConfig(max_steps=20, timeout_seconds=0.0001)
    simulator = BoundedSimulator(config=config)

    result = await simulator.run_simulation(scenario=sample_scenario)
    assert result.is_simulation is True
    assert result.status == "SIMULATION"


@pytest.mark.asyncio
async def test_hypothesis_candidate_invariants():
    """TC-SIM-05: Hypothesis candidate cannot have status=VERIFIED."""
    hyp = HypothesisCandidate(
        dream_id="dream-xyz",
        statement="Hypothesis claim.",
        status="HYPOTHESIS",
    )
    assert hyp.status == "HYPOTHESIS"
    assert hyp.requires_verification is True

    # Reject if status=VERIFIED
    with pytest.raises(ValueError):
        HypothesisCandidate(
            dream_id="dream-xyz",
            statement="Hypothesis claim.",
            status="VERIFIED",
        )
