"""Unit tests for Truth Maintenance System (TMS) and Automated Belief Revision (Sprint 24)."""

import pytest
import pytest_asyncio
from datetime import datetime, timezone

from nova.memory.knowledge_graph import KnowledgeGraphStore
from nova.memory.models import (
    ExtractedTriplet,
    MemoryStatus,
    RelationEdgeCreate,
)
from nova.memory.truth_maintenance import (
    ConflictType,
    ContradictionDetector,
    RevisionActionType,
    TruthMaintenanceEngine,
)
from nova.metacognition.error_journal import ErrorJournalStore


@pytest_asyncio.fixture
async def tms_setup():
    """Provide initialized KnowledgeGraphStore, ErrorJournalStore, and TruthMaintenanceEngine."""
    kg_store = KnowledgeGraphStore(db_url="sqlite+aiosqlite:///:memory:")
    await kg_store.initialize()
    error_journal = ErrorJournalStore()
    tms = TruthMaintenanceEngine(kg_store=kg_store, error_journal=error_journal)
    try:
        yield kg_store, error_journal, tms
    finally:
        await kg_store.close()


@pytest.mark.asyncio
async def test_functional_relation_conflict_superseding(tms_setup):
    """TC-24.3.01 & TC-24.3.02: Detect functional contradiction and supersede older belief with higher confidence."""
    kg_store, error_journal, tms = tms_setup

    # 1. Seed initial belief: Paris is capital of France (confidence: 0.80)
    old_rel = await kg_store.add_relation(
        RelationEdgeCreate(
            subject="France",
            predicate="capital_of",
            object="Lyon",
            confidence=0.70,
        )
    )

    # 2. Ingest newer, higher confidence fact: Paris is capital of France (confidence: 0.99)
    incoming = ExtractedTriplet(
        subject="France",
        predicate="capital_of",
        object="Paris",
        confidence=0.99,
    )

    new_rel, conflict = await tms.ingest_triplet(incoming, auto_resolve=True)

    assert conflict is not None
    assert conflict.conflict_type == ConflictType.FUNCTIONAL_VALUE_CONFLICT
    assert conflict.recommended_action == RevisionActionType.SUPERSEDE_EXISTING

    assert new_rel is not None
    assert new_rel.object_name == "Paris"
    assert new_rel.is_active is True

    # Check that old relation is now marked SUPERSEDED and deactivated
    old_rel_updated = await kg_store.get_relation(old_rel.id)
    assert old_rel_updated.status == MemoryStatus.SUPERSEDED.value
    assert old_rel_updated.is_active is False

    # Check revision log
    assert len(tms.revision_logs) == 1
    assert tms.revision_logs[0].action == RevisionActionType.SUPERSEDE_EXISTING
    assert tms.revision_logs[0].old_object == "Lyon"
    assert tms.revision_logs[0].new_object == "Paris"

    # Check error journal entry
    entries = list(error_journal._entries.values())
    assert len(entries) == 1
    assert "Belief revision" in entries[0].context


@pytest.mark.asyncio
async def test_reject_low_confidence_contradiction(tms_setup):
    """TC-24.3.01b: Reject incoming low-confidence contradiction against established high-confidence belief."""
    kg_store, error_journal, tms = tms_setup

    # Established fact (confidence: 0.99)
    await kg_store.add_relation(
        RelationEdgeCreate(
            subject="France",
            predicate="capital_of",
            object="Paris",
            confidence=0.99,
        )
    )

    # Ingest low confidence claim (confidence: 0.30)
    incoming_weak = ExtractedTriplet(
        subject="France",
        predicate="capital_of",
        object="Marseille",
        confidence=0.30,
    )

    new_rel, conflict = await tms.ingest_triplet(incoming_weak, auto_resolve=True)

    assert conflict is not None
    assert conflict.recommended_action == RevisionActionType.REJECT_INCOMING
    assert new_rel is None

    # Check active relations: only Paris should remain active
    active_rels = await kg_store.find_relations(subject="France", active_only=True)
    assert len(active_rels) == 1
    assert active_rels[0].object_name == "Paris"


@pytest.mark.asyncio
async def test_negation_predicates_contradiction(tms_setup):
    """TC-24.3.01c: Detect contradiction between opposing negation predicates (supports vs opposes)."""
    kg_store, error_journal, tms = tms_setup

    await kg_store.add_relation(
        RelationEdgeCreate(
            subject="Senator",
            predicate="supports",
            object="Bill_101",
            confidence=0.75,
        )
    )

    incoming_negation = ExtractedTriplet(
        subject="Senator",
        predicate="opposes",
        object="Bill_101",
        confidence=0.90,
    )

    new_rel, conflict = await tms.ingest_triplet(incoming_negation, auto_resolve=True)

    assert conflict is not None
    assert conflict.conflict_type == ConflictType.DIRECT_NEGATION
    assert conflict.recommended_action == RevisionActionType.SUPERSEDE_EXISTING

    assert new_rel is not None
    assert new_rel.predicate == "opposes"

    # Only opposes should be active
    active = await kg_store.find_relations(subject="Senator", active_only=True)
    assert len(active) == 1
    assert active[0].predicate == "opposes"


@pytest.mark.asyncio
async def test_reconcile_all_dormant_contradictions(tms_setup):
    """TC-24.3.06: Audit entire graph and reconcile existing multi-value anomalies on functional predicates."""
    kg_store, error_journal, tms = tms_setup

    # Insert two conflicting relations directly (simulating imported or legacy un-reconciled data)
    await kg_store.add_relation(
        RelationEdgeCreate(
            subject="Japan",
            predicate="capital_of",
            object="Kyoto",
            confidence=0.60,
        )
    )
    await kg_store.add_relation(
        RelationEdgeCreate(
            subject="Japan",
            predicate="capital_of",
            object="Tokyo",
            confidence=0.95,
        )
    )

    # Execute reconcile_all audit
    conflicts = await tms.reconcile_all(dry_run=False)
    assert len(conflicts) == 1
    assert conflicts[0].existing_relation.object_name == "Kyoto"

    # Verify only Tokyo is active
    active = await kg_store.find_relations(subject="Japan", active_only=True)
    assert len(active) == 1
    assert active[0].object_name == "Tokyo"
