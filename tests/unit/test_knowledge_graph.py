"""Unit tests for SQLite Knowledge Graph Engine and NetworkX bridge (Sprint 24)."""

import json
import pytest
import pytest_asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from nova.memory.knowledge_graph import KnowledgeGraphStore
from nova.memory.models import (
    EntityNodeCreate,
    MemoryStatus,
    RelationEdgeCreate,
)
from nova.memory.vector_store import VectorStore


@pytest_asyncio.fixture
async def in_memory_kg_store():
    """Provide an isolated in-memory SQLite KnowledgeGraphStore fixture."""
    store = KnowledgeGraphStore(db_url="sqlite+aiosqlite:///:memory:")
    await store.initialize()
    try:
        yield store
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_add_and_get_entity(in_memory_kg_store: KnowledgeGraphStore):
    """TC-24.1.01: Add entity and retrieve by ID, exact name, and canonical key."""
    entity = await in_memory_kg_store.add_entity(
        EntityNodeCreate(
            name="Paris",
            entity_type="location",
            aliases=["City of Light", "Paname"],
            properties={"country": "France", "population": 2161000},
        )
    )

    assert entity.id is not None
    assert entity.name == "Paris"
    assert entity.canonical_name == "paris"
    assert entity.entity_type == "location"
    assert "City of Light" in entity.aliases
    assert entity.properties.get("country") == "France"

    # Retrieve by exact name
    by_name = await in_memory_kg_store.get_entity("Paris")
    assert by_name is not None
    assert by_name.id == entity.id

    # Retrieve by canonical lowercase
    by_canonical = await in_memory_kg_store.get_entity("paris")
    assert by_canonical is not None
    assert by_canonical.id == entity.id


@pytest.mark.asyncio
async def test_get_or_create_entity_deduplication(in_memory_kg_store: KnowledgeGraphStore):
    """TC-24.1.01b: Ensure get_or_create_entity returns existing entity without duplicates."""
    e1 = await in_memory_kg_store.get_or_create_entity("Albert Einstein", entity_type="person")
    e2 = await in_memory_kg_store.get_or_create_entity("albert einstein", entity_type="person")
    assert e1.id == e2.id


@pytest.mark.asyncio
async def test_add_and_find_relations(in_memory_kg_store: KnowledgeGraphStore):
    """TC-24.1.02: Add directed relation and query by subject and predicate filters."""
    rel = await in_memory_kg_store.add_relation(
        RelationEdgeCreate(
            subject="Paris",
            predicate="capital_of",
            object="France",
            confidence=0.98,
            weight=1.0,
        )
    )

    assert rel.id is not None
    assert rel.subject_name == "Paris"
    assert rel.predicate == "capital_of"
    assert rel.object_name == "France"
    assert rel.confidence == 0.98
    assert rel.is_active is True

    # Find relations by subject
    results = await in_memory_kg_store.find_relations(subject="Paris")
    assert len(results) == 1
    assert results[0].predicate == "capital_of"

    # Find relations by predicate
    pred_results = await in_memory_kg_store.find_relations(predicate="capital_of")
    assert len(pred_results) == 1
    assert pred_results[0].object_name == "France"


@pytest.mark.asyncio
async def test_k_hop_neighborhood_subgraph(in_memory_kg_store: KnowledgeGraphStore):
    """TC-24.1.03: Query k-hop neighborhood subgraph via NetworkX bridge."""
    # Build a small chain: A -> B -> C -> D
    await in_memory_kg_store.add_relation(RelationEdgeCreate(subject="NodeA", predicate="links_to", object="NodeB"))
    await in_memory_kg_store.add_relation(RelationEdgeCreate(subject="NodeB", predicate="links_to", object="NodeC"))
    await in_memory_kg_store.add_relation(RelationEdgeCreate(subject="NodeC", predicate="links_to", object="NodeD"))

    # 1-hop from NodeB should include NodeA, NodeB, NodeC
    subgraph_1hop = await in_memory_kg_store.get_k_hop_neighborhood("NodeB", max_hops=1)
    node_names_1 = {n.name for n in subgraph_1hop.nodes}
    assert "NodeA" in node_names_1
    assert "NodeB" in node_names_1
    assert "NodeC" in node_names_1
    assert "NodeD" not in node_names_1

    # 2-hop from NodeA should include NodeA, NodeB, NodeC
    subgraph_2hop = await in_memory_kg_store.get_k_hop_neighborhood("NodeA", max_hops=2)
    node_names_2 = {n.name for n in subgraph_2hop.nodes}
    assert "NodeA" in node_names_2
    assert "NodeB" in node_names_2
    assert "NodeC" in node_names_2
    assert "NodeD" not in node_names_2


@pytest.mark.asyncio
async def test_find_shortest_path(in_memory_kg_store: KnowledgeGraphStore):
    """TC-24.1.04: Find shortest reasoning path between distant entity nodes."""
    await in_memory_kg_store.add_relation(RelationEdgeCreate(subject="Socrates", predicate="is_a", object="Human"))
    await in_memory_kg_store.add_relation(RelationEdgeCreate(subject="Human", predicate="is_a", object="Mortal"))

    path = await in_memory_kg_store.find_shortest_path("Socrates", "Mortal")
    assert path is not None
    assert len(path) == 2
    assert path[0]["from_node"] == "Socrates"
    assert path[0]["to_node"] == "Human"
    assert path[1]["from_node"] == "Human"
    assert path[1]["to_node"] == "Mortal"


@pytest.mark.asyncio
async def test_ground_entity_fuzzy_and_vector(in_memory_kg_store: KnowledgeGraphStore):
    """TC-24.1.05: Resolve entity surface forms and typos using grounding."""
    vec_store = VectorStore()
    in_memory_kg_store._vector_store = vec_store

    entity = await in_memory_kg_store.add_entity(
        EntityNodeCreate(
            name="Artificial Intelligence",
            aliases=["AI", "Machine Intelligence"],
            entity_type="concept",
        )
    )

    # Substring / alias match
    grounded = await in_memory_kg_store.ground_entity("AI")
    assert grounded is not None
    assert grounded.name == "Artificial Intelligence"

    # Fuzzy match
    grounded_typo = await in_memory_kg_store.ground_entity("Artificial Intelligenc")
    assert grounded_typo is not None
    assert grounded_typo.name == "Artificial Intelligence"


@pytest.mark.asyncio
async def test_update_and_delete_relations(in_memory_kg_store: KnowledgeGraphStore):
    """TC-24.1.08: Update relation status and test soft/hard deletion."""
    rel = await in_memory_kg_store.add_relation(
        RelationEdgeCreate(
            subject="Alpha",
            predicate="connects_to",
            object="Beta",
            confidence=0.9,
        )
    )

    # Soft deprecate
    updated = await in_memory_kg_store.update_relation_status(rel.id, status=MemoryStatus.SUPERSEDED, is_active=False)
    assert updated is not None
    assert updated.status == MemoryStatus.SUPERSEDED.value
    assert updated.is_active is False

    # Should not appear in active queries
    active = await in_memory_kg_store.find_relations(subject="Alpha", active_only=True)
    assert len(active) == 0

    # Appears in all queries
    all_rels = await in_memory_kg_store.find_relations(subject="Alpha", active_only=False)
    assert len(all_rels) == 1


@pytest.mark.asyncio
async def test_json_and_graphml_export_import(in_memory_kg_store: KnowledgeGraphStore):
    """TC-24.4.04: Export knowledge graph to JSON and GraphML, then verify re-import."""
    await in_memory_kg_store.add_relation(RelationEdgeCreate(subject="Earth", predicate="orbits", object="Sun"))
    await in_memory_kg_store.add_relation(RelationEdgeCreate(subject="Moon", predicate="orbits", object="Earth"))

    # JSON export
    exported = await in_memory_kg_store.export_json()
    assert exported["total_nodes"] >= 3
    assert exported["total_edges"] == 2

    # GraphML export
    with TemporaryDirectory() as tmp_dir:
        gml_path = Path(tmp_dir) / "test_graph.graphml"
        await in_memory_kg_store.export_graphml(str(gml_path))
        assert gml_path.exists()
        assert gml_path.stat().st_size > 50

        # Import into fresh store
        fresh_store = KnowledgeGraphStore(db_url="sqlite+aiosqlite:///:memory:")
        await fresh_store.initialize()
        try:
            count = await fresh_store.import_graphml(str(gml_path))
            assert count >= 2
            earth_rels = await fresh_store.find_relations(subject="Earth")
            assert len(earth_rels) == 1
            assert earth_rels[0].object_name == "Sun"
        finally:
            await fresh_store.close()
