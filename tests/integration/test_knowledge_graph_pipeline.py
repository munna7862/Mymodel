"""End-to-end integration test for Knowledge Graph Ingestion, Truth Maintenance & Retrieval (Sprint 24)."""

import pytest
import pytest_asyncio

from nova.memory.knowledge_graph import KnowledgeGraphStore
from nova.memory.models import MemoryStatus
from nova.memory.triplet_extractor import EntityRelationExtractor
from nova.memory.truth_maintenance import TruthMaintenanceEngine
from nova.metacognition.error_journal import ErrorJournalStore


@pytest_asyncio.fixture
async def e2e_pipeline_setup():
    """Setup full integrated pipeline components with an in-memory SQLite store."""
    kg_store = KnowledgeGraphStore(db_url="sqlite+aiosqlite:///:memory:")
    await kg_store.initialize()
    error_journal = ErrorJournalStore()
    tms = TruthMaintenanceEngine(kg_store=kg_store, error_journal=error_journal)
    extractor = EntityRelationExtractor()
    return kg_store, error_journal, tms, extractor


@pytest.mark.asyncio
async def test_end_to_end_knowledge_ingestion_and_revision(e2e_pipeline_setup):
    """TC-24.4.05: End-to-end flow: Text -> Extraction -> Ingestion -> Contradiction Resolution -> Subgraph Query."""
    kg_store, error_journal, tms, extractor = e2e_pipeline_setup

    # 1. Ingest initial document
    doc_1 = (
        "Berlin is the capital of Germany. "
        "Germany is located in Europe. "
        "Europe contains Germany."
    )
    triplets_1 = extractor.extract_from_text(doc_1, default_confidence=0.85)
    assert len(triplets_1) >= 2

    # Ingest through TMS
    for t in triplets_1:
        await tms.ingest_triplet(t)

    # Verify initial graph state
    subgraph_initial = await kg_store.get_k_hop_neighborhood("Germany", max_hops=2)
    assert len(subgraph_initial.nodes) >= 2
    assert any(e.object_name == "Germany" or e.subject_name == "Germany" for e in subgraph_initial.edges)

    # 2. Ingest conflicting update (e.g. outdated historical or revised claim with higher confidence)
    doc_2 = "Bonn is the capital of Germany."
    triplets_2 = extractor.extract_from_text(doc_2, default_confidence=0.98)
    assert len(triplets_2) >= 1

    # Ingest through TMS (Bonn with 0.98 confidence supersedes Berlin with 0.85 confidence)
    for t in triplets_2:
        await tms.ingest_triplet(t)

    # Verify active relation is now Bonn
    active_capitals = await kg_store.find_relations(object_="Germany", predicate="capital_of", active_only=True)
    assert len(active_capitals) == 1
    assert active_capitals[0].subject_name == "Bonn"

    # Verify Berlin is marked superseded
    all_capitals = await kg_store.find_relations(object_="Germany", predicate="capital_of", active_only=False)
    assert len(all_capitals) == 2
    berlin_rel = next(r for r in all_capitals if r.subject_name == "Berlin")
    assert berlin_rel.status == MemoryStatus.SUPERSEDED.value
    assert berlin_rel.is_active is False

    # Verify error journal logged the revision
    assert len(error_journal._entries) >= 1

    # 3. Path reasoning over the updated graph: Bonn -> Germany -> Europe
    path = await kg_store.find_shortest_path("Bonn", "Europe")
    assert path is not None
    assert len(path) == 2
