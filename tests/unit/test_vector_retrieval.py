"""Comprehensive automated test suite for CPU vector indexing, hybrid retrieval, and memory consolidation."""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import AsyncGenerator, List

import pytest
import pytest_asyncio

from nova.memory.consolidation import (
    BudgetFitResult,
    ContextBudgetManager,
    MemoryConsolidator,
)
from nova.memory.models import (
    EmbeddingOutboxItem,
    MemoryItem,
    MemoryItemCreate,
    MemoryStatus,
    MemoryType,
    OutboxAction,
    OutboxStatus,
)
from nova.memory.retrieval import (
    HybridRetrievalEngine,
    HybridRetrievalWeights,
    ScoredMemoryItem,
)
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.memory.vector_store import (
    CPUEmbeddingPipeline,
    VectorEntry,
    VectorSearchResult,
    VectorStore,
    rebuild_vector_index,
)


@pytest_asyncio.fixture
async def in_memory_store() -> AsyncGenerator[SQLiteMemoryStore, None]:
    """Fixture providing an isolated in-memory SQLite store."""
    store = SQLiteMemoryStore(db_url="sqlite+aiosqlite:///:memory:")
    await store.initialize()
    yield store
    await store.close()


@pytest.fixture
def vector_store(tmp_path: Path) -> VectorStore:
    """Fixture providing an isolated temporary VectorStore."""
    index_file = tmp_path / "test_vector_index.json"
    return VectorStore(index_path=index_file)


class TestCPUVectorStore:
    """Test suite for Module A: CPU-Based Vector Store & Embeddings."""

    def test_tc_vec_001_cpu_embedding_generation(self) -> None:
        """TC-VEC-001: Generate normalized dense vector embeddings on CPU with consistent dimensions."""
        pipeline = CPUEmbeddingPipeline(dimension=384)
        vec1 = pipeline.embed_text("Nova AI system architecture and neural memory.")
        assert len(vec1) == 384
        # L2 norm check
        norm_sq = sum(x * x for x in vec1)
        assert pytest.approx(norm_sq, abs=1e-4) == 1.0

        # Determinism check
        vec2 = pipeline.embed_text("Nova AI system architecture and neural memory.")
        assert vec1 == vec2

    def test_tc_vec_002_add_single_vector(self, vector_store: VectorStore) -> None:
        """TC-VEC-002: Add single memory vector to index."""
        vector_store.add("mem-1", "User prefers concise Python code.", {"type": "semantic"})
        assert vector_store.count() == 1
        entry = vector_store.get("mem-1")
        assert entry is not None
        assert entry.memory_id == "mem-1"
        assert entry.content == "User prefers concise Python code."
        assert entry.metadata["type"] == "semantic"

    def test_tc_vec_003_batch_vector_upsert(self, vector_store: VectorStore) -> None:
        """TC-VEC-003: Batch vector upsert."""
        items = [
            (f"mem-{i}", f"Memory content number {i} regarding machine learning.", {"idx": i})
            for i in range(10)
        ]
        vector_store.add_batch(items)
        assert vector_store.count() == 10

    def test_tc_vec_004_vector_cosine_similarity_search(self, vector_store: VectorStore) -> None:
        """TC-VEC-004: Vector cosine similarity search returns top-k nearest neighbors ranked by similarity."""
        vector_store.add("doc-sql", "PostgreSQL and SQLite relational database storage.")
        vector_store.add("doc-ai", "Deep learning neural network model training.")
        vector_store.add("doc-rag", "Retrieval augmented generation vector embeddings.")

        results = vector_store.search("neural network deep learning", top_k=2)
        assert len(results) == 2
        assert results[0].memory_id == "doc-ai"
        assert results[0].similarity >= results[1].similarity

    def test_tc_vec_005_persistence_and_reload(self, tmp_path: Path) -> None:
        """TC-VEC-005: Vector index persistence to disk and reloading."""
        index_file = tmp_path / "persistent_index.json"
        store1 = VectorStore(index_path=index_file)
        store1.add("item-1", "First persistent memory item.")
        store1.add("item-2", "Second persistent memory item.")
        store1.save()

        assert index_file.exists()

        store2 = VectorStore(index_path=index_file)
        assert store2.count() == 2
        entry = store2.get("item-1")
        assert entry is not None
        assert entry.content == "First persistent memory item."

    def test_tc_vec_006_vector_deletion(self, vector_store: VectorStore) -> None:
        """TC-VEC-006: Remove vector from index."""
        vector_store.add("del-1", "Item to be deleted.")
        assert vector_store.count() == 1
        deleted = vector_store.delete("del-1")
        assert deleted is True
        assert vector_store.count() == 0
        assert vector_store.get("del-1") is None

    def test_tc_vec_007_search_empty_index(self, vector_store: VectorStore) -> None:
        """TC-VEC-007: Search against empty index returns empty list gracefully."""
        results = vector_store.search("any query", top_k=5)
        assert results == []


class TestOutboxSyncAndRebuild:
    """Test suite for Module B: Outbox Synchronization & Rebuildability."""

    @pytest.mark.asyncio
    async def test_tc_sync_001_outbox_record_creation(self, in_memory_store: SQLiteMemoryStore) -> None:
        """TC-SYNC-001: Writing memory generates pending outbox entry."""
        item = await in_memory_store.create(
            MemoryItemCreate(content="Outbox test record", type="episodic")
        )
        pending = await in_memory_store.get_pending_outbox_items()
        assert len(pending) == 1
        assert pending[0].memory_id == item.id
        assert pending[0].action == OutboxAction.UPSERT
        assert pending[0].status == OutboxStatus.PENDING

    @pytest.mark.asyncio
    async def test_tc_sync_002_outbox_drain_and_sync(
        self,
        in_memory_store: SQLiteMemoryStore,
        vector_store: VectorStore,
    ) -> None:
        """TC-SYNC-002: Pending outbox records are synchronized to Vector Store and marked processed."""
        await in_memory_store.create(MemoryItemCreate(content="Sync item 1"))
        await in_memory_store.create(MemoryItemCreate(content="Sync item 2"))

        assert vector_store.count() == 0
        processed_count = await in_memory_store.sync_outbox(vector_store)
        assert processed_count == 2
        assert vector_store.count() == 2

        # Check that outbox is now drained
        pending = await in_memory_store.get_pending_outbox_items()
        assert len(pending) == 0

    @pytest.mark.asyncio
    async def test_tc_sync_003_wipe_and_rebuild_from_sqlite(
        self,
        in_memory_store: SQLiteMemoryStore,
        vector_store: VectorStore,
    ) -> None:
        """TC-SYNC-003: Complete vector index wipe and rebuilding strictly from SQLite."""
        mem1 = await in_memory_store.create(MemoryItemCreate(content="Rebuild memory alpha", type="semantic"))
        mem2 = await in_memory_store.create(MemoryItemCreate(content="Rebuild memory beta", type="procedural"))

        await in_memory_store.sync_outbox(vector_store)
        assert vector_store.count() == 2

        # Physically wipe vector store
        vector_store.clear()
        assert vector_store.count() == 0

        # Rebuild from SQLite
        rebuilt_count = await rebuild_vector_index(in_memory_store, vector_store)
        assert rebuilt_count == 2
        assert vector_store.count() == 2
        assert vector_store.get(mem1.id) is not None
        assert vector_store.get(mem2.id) is not None

    @pytest.mark.asyncio
    async def test_tc_sync_004_rebuild_filters_non_active_memories(
        self,
        in_memory_store: SQLiteMemoryStore,
        vector_store: VectorStore,
    ) -> None:
        """TC-SYNC-004: Vector index rebuild only indexes ACTIVE memories, omitting SUPERSEDED/ARCHIVED."""
        m_active = await in_memory_store.create(MemoryItemCreate(content="Active memory"))
        m_archive = await in_memory_store.create(MemoryItemCreate(content="To be archived"))
        await in_memory_store.delete(m_archive.id, hard_delete=False)  # sets to ARCHIVED

        rebuilt = await rebuild_vector_index(in_memory_store, vector_store)
        assert rebuilt == 1
        assert vector_store.get(m_active.id) is not None
        assert vector_store.get(m_archive.id) is None


class TestHybridRetrievalEngine:
    """Test suite for Module C: Hybrid Retrieval Scoring Engine."""

    @pytest.mark.asyncio
    async def test_tc_ret_001_default_hybrid_scoring_formula(
        self,
        in_memory_store: SQLiteMemoryStore,
        vector_store: VectorStore,
    ) -> None:
        """TC-RET-001: Hybrid scoring with default weights (0.40, 0.20, 0.15, 0.15, 0.10)."""
        engine = HybridRetrievalEngine(in_memory_store, vector_store)

        m1 = await in_memory_store.create(
            MemoryItemCreate(
                content="Quantum computing algorithms and entanglement.",
                importance=0.9,
                confidence=1.0,
                type="semantic",
            )
        )
        m2 = await in_memory_store.create(
            MemoryItemCreate(
                content="Baking chocolate chip cookies in the kitchen.",
                importance=0.2,
                confidence=0.5,
                type="episodic",
            )
        )

        await in_memory_store.sync_outbox(vector_store)

        results = await engine.retrieve("quantum computing algorithms", top_k=5)
        assert len(results) == 2
        assert results[0].memory.id == m1.id
        assert results[0].hybrid_score > results[1].hybrid_score
        assert "semantic" in results[0].score_breakdown
        assert "importance" in results[0].score_breakdown

    @pytest.mark.asyncio
    async def test_tc_ret_002_custom_score_weights(
        self,
        in_memory_store: SQLiteMemoryStore,
        vector_store: VectorStore,
    ) -> None:
        """TC-RET-002: Custom weights configuration (e.g. prioritizing importance over semantic)."""
        engine = HybridRetrievalEngine(in_memory_store, vector_store)

        # High semantic match, low importance
        m_sem = await in_memory_store.create(
            MemoryItemCreate(content="Python programming language syntax.", importance=0.1)
        )
        # Low semantic match, high importance
        m_imp = await in_memory_store.create(
            MemoryItemCreate(content="Critical server credentials and safety rules.", importance=1.0)
        )

        await in_memory_store.sync_outbox(vector_store)

        # Custom weights heavily favoring importance
        custom_weights = HybridRetrievalWeights(
            semantic=0.1,
            importance=0.8,
            recency=0.05,
            relevance=0.05,
            confidence=0.0,
        )

        results = await engine.retrieve("Python programming", top_k=2, weights=custom_weights)
        assert len(results) == 2
        assert results[0].memory.id == m_imp.id

    def test_tc_ret_003_recency_decay_calculation(self) -> None:
        """TC-RET-003: Recency score decays monotonically with time elapsed."""
        now = datetime.now(timezone.utc)
        one_hour_ago = now - timedelta(hours=1)
        seven_days_ago = now - timedelta(days=7)
        thirty_days_ago = now - timedelta(days=30)

        score_now = HybridRetrievalEngine.compute_recency_score(now, half_life_days=7.0, reference_time=now)
        score_1h = HybridRetrievalEngine.compute_recency_score(one_hour_ago, half_life_days=7.0, reference_time=now)
        score_7d = HybridRetrievalEngine.compute_recency_score(seven_days_ago, half_life_days=7.0, reference_time=now)
        score_30d = HybridRetrievalEngine.compute_recency_score(thirty_days_ago, half_life_days=7.0, reference_time=now)

        assert score_now == 1.0
        assert score_now >= score_1h >= score_7d >= score_30d
        assert pytest.approx(score_7d, abs=0.01) == 0.5  # 1 half-life = 0.5


class TestSimulationAndContextBudgeting:
    """Test suite for Module D: Simulation Isolation & Context Budgeting."""

    @pytest.mark.asyncio
    async def test_tc_iso_001_simulation_excluded_by_default(
        self,
        in_memory_store: SQLiteMemoryStore,
        vector_store: VectorStore,
    ) -> None:
        """TC-ISO-001: Simulation memories are excluded by default in retrieval."""
        engine = HybridRetrievalEngine(in_memory_store, vector_store)

        real_mem = await in_memory_store.create(
            MemoryItemCreate(content="Real user preference: dark mode enabled.", is_simulation=False)
        )
        sim_mem = await in_memory_store.create(
            MemoryItemCreate(content="Simulated synthetic user preference: dark mode.", is_simulation=True)
        )

        await in_memory_store.sync_outbox(vector_store)

        results = await engine.retrieve("dark mode preference", include_simulation=False)
        retrieved_ids = [r.memory.id for r in results]
        assert real_mem.id in retrieved_ids
        assert sim_mem.id not in retrieved_ids

    @pytest.mark.asyncio
    async def test_tc_iso_002_explicit_simulation_retrieval(
        self,
        in_memory_store: SQLiteMemoryStore,
        vector_store: VectorStore,
    ) -> None:
        """TC-ISO-002: Simulation memories included when explicitly requested."""
        engine = HybridRetrievalEngine(in_memory_store, vector_store)

        sim_mem = await in_memory_store.create(
            MemoryItemCreate(content="Simulated hypothetical scenario test.", is_simulation=True)
        )
        await in_memory_store.sync_outbox(vector_store)

        results = await engine.retrieve("hypothetical scenario", include_simulation=True)
        retrieved_ids = [r.memory.id for r in results]
        assert sim_mem.id in retrieved_ids

    def test_tc_bud_001_context_token_budget_enforcement(self) -> None:
        """TC-BUD-001: Context token budget limits returned candidates within bounds."""
        manager = ContextBudgetManager(chars_per_token=4.0)

        # Create distinct dummy scored items so they are not pruned by deduplication
        items = [
            ScoredMemoryItem(
                memory=MemoryItem(
                    id=f"m-{i}",
                    type="episodic",
                    content=f"Unique topic heading {i} with distinct terminology alpha beta gamma delta {i} " * 5,
                ),
                hybrid_score=1.0 - (i * 0.05),
            )
            for i in range(10)
        ]

        fit_result = manager.fit_budget(items, max_tokens=100, deduplicate_first=False)
        assert fit_result.total_tokens <= 100
        assert len(fit_result.items) < len(items)
        assert fit_result.dropped_count > 0

    def test_tc_bud_002_candidate_deduplication(self) -> None:
        """TC-BUD-002: Duplicate or near-identical candidates are pruned."""
        manager = ContextBudgetManager()

        item1 = ScoredMemoryItem(
            memory=MemoryItem(id="m1", type="semantic", content="Nova memory engine uses SQLite for authoritative data."),
            hybrid_score=0.95,
        )
        item2 = ScoredMemoryItem(
            memory=MemoryItem(id="m2", type="semantic", content="Nova memory engine uses SQLite for authoritative data storage."),
            hybrid_score=0.85,
        )
        item3 = ScoredMemoryItem(
            memory=MemoryItem(id="m3", type="semantic", content="Completely unrelated topic regarding solar astronomy."),
            hybrid_score=0.70,
        )

        deduped, dropped = manager.deduplicate([item1, item2, item3], similarity_threshold=0.75)
        assert dropped == 1
        assert len(deduped) == 2
        assert deduped[0].memory.id == "m1"
        assert deduped[1].memory.id == "m3"


class TestMemoryConsolidation:
    """Test suite for Module E: Non-Destructive Memory Consolidation."""

    @pytest.mark.asyncio
    async def test_tc_con_001_consolidate_low_priority_memories(
        self,
        in_memory_store: SQLiteMemoryStore,
        vector_store: VectorStore,
    ) -> None:
        """TC-CON-001: Non-destructively consolidate multiple records into a summary record."""
        consolidator = MemoryConsolidator()

        m1 = await in_memory_store.create(MemoryItemCreate(content="User visited Tokyo in 2021.", importance=0.3))
        m2 = await in_memory_store.create(MemoryItemCreate(content="User visited Kyoto in 2022.", importance=0.3))
        m3 = await in_memory_store.create(MemoryItemCreate(content="User visited Osaka in 2023.", importance=0.3))

        consolidated = await consolidator.consolidate_memories(
            sqlite_store=in_memory_store,
            memory_ids=[m1.id, m2.id, m3.id],
            summary_content="User traveled to Japanese cities Tokyo, Kyoto, and Osaka between 2021 and 2023.",
            vector_store=vector_store,
        )

        assert consolidated.status == MemoryStatus.ACTIVE
        assert "Tokyo, Kyoto, and Osaka" in consolidated.content
        assert consolidated.provenance["source_count"] == 3
        assert m1.id in consolidated.provenance["source_ids"]

        # Check that source memories were non-destructively transitioned to CONSOLIDATED
        s1 = await in_memory_store.get(m1.id)
        s2 = await in_memory_store.get(m2.id)
        s3 = await in_memory_store.get(m3.id)
        assert s1.status == MemoryStatus.CONSOLIDATED
        assert s2.status == MemoryStatus.CONSOLIDATED
        assert s3.status == MemoryStatus.CONSOLIDATED
        assert s1.provenance["consolidated_into_id"] == consolidated.id

    @pytest.mark.asyncio
    async def test_tc_con_003_non_destructive_invariant(
        self,
        in_memory_store: SQLiteMemoryStore,
    ) -> None:
        """TC-CON-003: Physical records are preserved in SQLite after consolidation."""
        consolidator = MemoryConsolidator()
        m1 = await in_memory_store.create(MemoryItemCreate(content="Preserved item alpha", importance=0.2))
        m2 = await in_memory_store.create(MemoryItemCreate(content="Preserved item beta", importance=0.2))

        await consolidator.consolidate_memories(in_memory_store, [m1.id, m2.id])

        # Query all records including CONSOLIDATED
        all_records = await in_memory_store.query(status=None)
        assert len(all_records) == 3  # 2 consolidated sources + 1 new summary
