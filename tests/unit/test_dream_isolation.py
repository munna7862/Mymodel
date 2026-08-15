"""Unit and integration tests for memory simulation isolation guardrails and contamination prevention."""

from __future__ import annotations

import pytest
import pytest_asyncio

from nova.memory.isolation import (
    SimulationContaminationError,
    SimulationIsolationValidator,
    SimulationRecord,
    SimulationStatus,
)
from nova.memory.models import MemoryItem, MemoryItemCreate, MemoryItemUpdate, MemoryStatus
from nova.memory.sqlite_store import SQLiteMemoryStore


@pytest_asyncio.fixture
async def store():
    """Create an isolated in-memory SQLite store."""
    s = SQLiteMemoryStore(db_url="sqlite+aiosqlite:///:memory:")
    await s.initialize()
    yield s
    await s.close()


@pytest.mark.asyncio
async def test_simulation_record_validation():
    """Verify SimulationRecord enforces is_simulation=True and rejects VERIFIED status."""
    rec = SimulationRecord(
        title="Post-Quantum Lattice Scenario",
        content="Simulated scenario where lattice cryptography is broken.",
        parent_memory_refs=["mem-123", "mem-456"],
        novelty_seed="What if Shor's algorithm scales to lattices?",
    )
    assert rec.is_simulation is True
    assert rec.status == "SIMULATION"
    assert rec.dream_id is not None
    assert len(rec.parent_memory_refs) == 2

    # Attempting to create SimulationRecord with is_simulation=False must fail
    with pytest.raises(ValueError):
        SimulationRecord(
            title="Invalid Record",
            content="Content",
            is_simulation=False,
        )

    # Attempting to create SimulationRecord with status="VERIFIED" must fail
    with pytest.raises(ValueError):
        SimulationRecord(
            title="Invalid Status",
            content="Content",
            status="VERIFIED",
        )


@pytest.mark.asyncio
async def test_storage_rejects_simulation_as_verified(store: SQLiteMemoryStore):
    """TC-ISOL-01: Storage layer must reject simulation record attempting to write itself as VERIFIED."""
    # Test 1: Direct dictionary creation payload with is_simulation=True and status=VERIFIED
    with pytest.raises(SimulationContaminationError) as exc_info1:
        SimulationIsolationValidator.validate_create({
            "content": "Hypothetical finding that is not verified.",
            "type": "reflection",
            "is_simulation": True,
            "status": "VERIFIED",
        })
    assert "Simulations cannot be written directly as VERIFIED" in str(exc_info1.value)

    # Test 2: MemoryItem with verification_state="VERIFIED" in provenance
    invalid_item = MemoryItem(
        type="reflection",
        content="Hypothetical finding claiming verification in provenance.",
        is_simulation=True,
        provenance={"verification_state": "VERIFIED"},
    )
    with pytest.raises(SimulationContaminationError) as exc_info2:
        await store.create(invalid_item)
    assert "forbidden verification_state" in str(exc_info2.value)


@pytest.mark.asyncio
async def test_storage_accepts_valid_simulation_record(store: SQLiteMemoryStore):
    """TC-ISOL-02: Storage layer stores valid simulation records cleanly."""
    sim_rec = SimulationRecord(
        title="Valid Sandbox Run",
        content="Sandbox counterfactual narrative.",
        parent_memory_refs=["parent-1"],
        novelty_seed="Test novelty",
    )
    create_payload = sim_rec.to_memory_item_create()
    stored = await store.create(create_payload)

    assert stored.id is not None
    assert stored.is_simulation is True
    assert stored.source_type == "simulation"
    assert stored.provenance.get("dream_id") == sim_rec.dream_id
    assert stored.provenance.get("parent_memory_refs") == ["parent-1"]


@pytest.mark.asyncio
async def test_factual_retrieval_excludes_simulations_by_default(store: SQLiteMemoryStore):
    """TC-ISOL-03: Default factual queries must exclude simulation records."""
    # Seed 3 factual memories
    for i in range(3):
        await store.create(
            MemoryItemCreate(
                content=f"Factual ground truth memory {i + 1}",
                type="semantic",
                is_simulation=False,
            )
        )

    # Seed 3 simulation memories
    for i in range(3):
        sim = SimulationRecord(
            title=f"Simulation {i + 1}",
            content=f"Counterfactual narrative {i + 1}",
        )
        await store.create(sim.to_memory_item_create())

    # Default query (include_simulations=False)
    factual_results = await store.query()
    assert len(factual_results) == 3
    assert all(not m.is_simulation for m in factual_results)
    assert all(m.source_type != "simulation" for m in factual_results)


@pytest.mark.asyncio
async def test_explicit_simulation_retrieval(store: SQLiteMemoryStore):
    """TC-ISOL-04 & TC-ISOL-05: Explicit queries can retrieve simulations or only simulations."""
    await store.create(
        MemoryItemCreate(
            content="Factual memory Alpha",
            type="semantic",
            is_simulation=False,
        )
    )
    sim = SimulationRecord(
        title="Simulation Beta",
        content="Counterfactual memory Beta",
    )
    await store.create(sim.to_memory_item_create())

    # Query with include_simulations=True
    all_results = await store.query(include_simulations=True)
    assert len(all_results) == 2

    # Query with only_simulations=True
    sim_only = await store.query(only_simulations=True)
    assert len(sim_only) == 1
    assert sim_only[0].is_simulation is True
    assert "Counterfactual" in sim_only[0].content


@pytest.mark.asyncio
async def test_tamper_prevention_on_update(store: SQLiteMemoryStore):
    """TC-ISOL-06: Existing simulation records cannot be stripped of is_simulation or updated to VERIFIED."""
    sim = SimulationRecord(
        title="Protected Simulation",
        content="Simulation content.",
    )
    stored = await store.create(sim.to_memory_item_create())

    # Attempt to update status to VERIFIED via dictionary update
    with pytest.raises(SimulationContaminationError):
        await store.update(stored.id, {"status": "VERIFIED"})

    # Attempt to strip is_simulation flag directly
    with pytest.raises(SimulationContaminationError):
        await store.update(stored.id, MemoryItemUpdate(is_simulation=False))


@pytest.mark.asyncio
async def test_filter_factual_memories_utility():
    """Verify SimulationIsolationValidator.filter_factual_memories helper."""
    mem_fact = MemoryItem(type="semantic", content="Fact 1", is_simulation=False)
    mem_sim = MemoryItem(type="reflection", content="Sim 1", is_simulation=True)
    mem_prov_sim = MemoryItem(
        type="reflection",
        content="Sim 2",
        is_simulation=False,
        provenance={"is_simulation": True},
    )

    filtered = SimulationIsolationValidator.filter_factual_memories([mem_fact, mem_sim, mem_prov_sim])
    assert len(filtered) == 1
    assert filtered[0].content == "Fact 1"

    all_included = SimulationIsolationValidator.filter_factual_memories(
        [mem_fact, mem_sim, mem_prov_sim], include_simulations=True
    )
    assert len(all_included) == 3
