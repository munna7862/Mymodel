"""Unit tests for Bounded Dream Scenario Generator and Simulation Metadata Contracts."""

from __future__ import annotations

import pytest

from nova.dreams.generator import (
    DreamGenerationConfig,
    DreamScenario,
    DreamScenarioGenerator,
    NoveltySeed,
)
from nova.memory.models import MemoryItem
from nova.model.mock import MockProvider
from nova.model.schemas import GenerationRequest, GenerationResult, TokenUsage


@pytest.mark.asyncio
async def test_novelty_seed_creation():
    """Verify NoveltySeed model creation and validation."""
    seed = NoveltySeed(
        prompt="What if zero-knowledge proofs could verify subjective intent?",
        domain="cryptography",
        divergence_level=0.85,
        tags=["crypto", "intent"],
    )
    assert seed.seed_id is not None
    assert seed.divergence_level == 0.85
    assert len(seed.tags) == 2


@pytest.mark.asyncio
async def test_dream_scenario_mandatory_metadata():
    """TC-DREAM-02: Verify 100% of dream records carry mandatory simulation metadata."""
    scenario = DreamScenario(
        title="Decentralized Intent Routing",
        premise="Suppose intent is verifiable via cryptographic zero knowledge proofs.",
        exploration_goals=["Assess scalability", "Detect verification bottlenecks"],
        parent_memory_refs=["mem-abc-123"],
        novelty_seed="Intent ZKP",
        is_simulation=True,
        status="SIMULATION",
        tokens_used=120,
    )
    assert scenario.is_simulation is True
    assert scenario.status == "SIMULATION"
    assert scenario.dream_id is not None
    assert scenario.parent_memory_refs == ["mem-abc-123"]

    # Reject if is_simulation=False
    with pytest.raises(ValueError):
        DreamScenario(
            title="Invalid",
            premise="Premise",
            novelty_seed="Seed",
            is_simulation=False,
        )

    # Reject if status=VERIFIED
    with pytest.raises(ValueError):
        DreamScenario(
            title="Invalid",
            premise="Premise",
            novelty_seed="Seed",
            status="VERIFIED",
        )


@pytest.mark.asyncio
async def test_bounded_scenario_generation_deterministic():
    """TC-DREAM-01: Bounded scenario generation with deterministic fallback."""
    generator = DreamScenarioGenerator()
    concepts = [
        MemoryItem(id="mem-1", type="semantic", content="Neural attention mechanisms enable long-range contextual weighting."),
        MemoryItem(id="mem-2", type="semantic", content="Sparse mixture of experts routes tokens to sub-networks."),
    ]
    seed = NoveltySeed(prompt="What if routing paths could negotiate bandwidth dynamically?")

    scenario = await generator.generate_scenario(concepts=concepts, novelty_seed=seed)

    assert scenario.is_simulation is True
    assert scenario.status == "SIMULATION"
    assert len(scenario.parent_memory_refs) == 2
    assert "mem-1" in scenario.parent_memory_refs
    assert "mem-2" in scenario.parent_memory_refs
    assert scenario.tokens_used <= 3000
    assert len(scenario.exploration_goals) > 0


@pytest.mark.asyncio
async def test_bounded_scenario_generation_with_provider():
    """TC-DREAM-01: Bounded scenario generation using MockModelProvider with JSON response."""
    mock_json = '{"title": "Dynamic MoE Negotiation", "premise": "Routing paths bid for bandwidth in real-time.", "goals": ["Measure throughput", "Evaluate latency"]}'
    mock_provider = MockProvider(default_response=mock_json)

    generator = DreamScenarioGenerator(provider=mock_provider)
    scenario = await generator.generate_scenario(
        concepts=["Neural networks", "Market economics"],
        novelty_seed="Dynamic bidding for attention heads",
        parent_memory_refs=["mem-market-1"],
    )

    assert scenario.title == "Dynamic MoE Negotiation"
    assert scenario.is_simulation is True
    assert scenario.status == "SIMULATION"
    assert scenario.parent_memory_refs == ["mem-market-1"]
    assert len(scenario.exploration_goals) == 2


@pytest.mark.asyncio
async def test_token_budget_ceiling_enforcement():
    """TC-DREAM-03: Ensure token budget ceiling (max_tokens <= 3000) is enforced."""
    config = DreamGenerationConfig(max_tokens=500)
    generator = DreamScenarioGenerator(config=config)

    scenario = await generator.generate_scenario(
        concepts=["Concept A", "Concept B"],
        novelty_seed="Test novelty seed",
    )
    assert scenario.tokens_used <= 500
