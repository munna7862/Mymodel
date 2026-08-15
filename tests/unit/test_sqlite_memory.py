"""Comprehensive unit and integration test suite for SQLite Memory Store & Authoritative Data Models."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from pydantic import ValidationError

from nova.memory.migrations import ensure_db_directory, init_db
from nova.memory.models import (
    MemoryDBModel,
    MemoryItem,
    MemoryItemCreate,
    MemoryItemUpdate,
    MemoryStatus,
    MemoryType,
)
from nova.memory.sqlite_store import SQLiteMemoryStore


@pytest_asyncio.fixture
async def memory_store(tmp_path: Path) -> AsyncGenerator[SQLiteMemoryStore, None]:
    """Provide a fresh, isolated SQLiteMemoryStore backed by a temporary file."""
    db_file = tmp_path / "test_nova.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    store = SQLiteMemoryStore(db_url=db_url)
    await store.initialize()
    yield store
    await store.close()


@pytest_asyncio.fixture
async def in_memory_store() -> AsyncGenerator[SQLiteMemoryStore, None]:
    """Provide a fast in-memory SQLiteMemoryStore."""
    store = SQLiteMemoryStore(db_url="sqlite+aiosqlite:///:memory:")
    await store.initialize()
    yield store
    await store.close()


# ============================================================================
# Module A: Data Models & Pydantic Validation Tests
# ============================================================================


class TestMemoryModels:
    """Test suite for memory schema, data types, boundaries, and conversions."""

    def test_tc_mem_001_valid_memory_item_instantiation(self) -> None:
        """TC-MEM-001: Complete valid payload with all 14 fields."""
        item = MemoryItem(
            id="11111111-1111-1111-1111-111111111111",
            type=MemoryType.SEMANTIC.value,
            content="User prefers Python over JavaScript.",
            created_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            updated_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            importance=0.85,
            confidence=0.95,
            provenance={"source": "chat_session_42", "extracted_by": "reflection_engine"},
            source_type="user",
            source_id="msg_999",
            status=MemoryStatus.ACTIVE,
            version=1,
            supersedes_id=None,
            is_simulation=False,
        )

        assert item.id == "11111111-1111-1111-1111-111111111111"
        assert item.type == "semantic"
        assert item.content == "User prefers Python over JavaScript."
        assert item.importance == 0.85
        assert item.confidence == 0.95
        assert item.provenance["source"] == "chat_session_42"
        assert item.source_type == "user"
        assert item.source_id == "msg_999"
        assert item.status == MemoryStatus.ACTIVE
        assert item.version == 1
        assert item.supersedes_id is None
        assert item.is_simulation is False

    def test_tc_mem_002_default_field_values(self) -> None:
        """TC-MEM-002: Default values are properly generated."""
        item = MemoryItem(
            type="episodic",
            content="Agent executed tool successfully.",
        )

        assert item.id is not None
        assert len(item.id) == 36
        assert item.version == 1
        assert item.status == MemoryStatus.ACTIVE
        assert item.importance == 0.5
        assert item.confidence == 1.0
        assert item.is_simulation is False
        assert isinstance(item.created_at, datetime)
        assert isinstance(item.updated_at, datetime)
        assert item.provenance == {}

    def test_tc_mem_003_lifecycle_state_enum_coverage(self) -> None:
        """TC-MEM-003: All 6 lifecycle states are supported."""
        states = [
            MemoryStatus.ACTIVE,
            MemoryStatus.LOW_PRIORITY,
            MemoryStatus.CONSOLIDATED,
            MemoryStatus.SUPERSEDED,
            MemoryStatus.CONTRADICTED,
            MemoryStatus.ARCHIVED,
        ]

        for s in states:
            item = MemoryItem(type="core", content="Test state", status=s)
            assert item.status == s

    def test_tc_mem_004_invalid_lifecycle_state_rejection(self) -> None:
        """TC-MEM-004: Invalid state string raises validation error."""
        with pytest.raises(ValidationError):
            MemoryItem(type="core", content="Test", status="INVALID_STATE")  # type: ignore[arg-type]

    def test_tc_mem_005_importance_boundary_check(self) -> None:
        """TC-MEM-005: Importance score outside [0.0, 1.0] is rejected."""
        with pytest.raises(ValidationError):
            MemoryItem(type="core", content="Test", importance=-0.1)

        with pytest.raises(ValidationError):
            MemoryItem(type="core", content="Test", importance=1.1)

    def test_tc_mem_006_confidence_boundary_check(self) -> None:
        """TC-MEM-006: Confidence score outside [0.0, 1.0] is rejected."""
        with pytest.raises(ValidationError):
            MemoryItem(type="core", content="Test", confidence=-0.5)

        with pytest.raises(ValidationError):
            MemoryItem(type="core", content="Test", confidence=1.5)

    def test_tc_mem_007_empty_content_rejection(self) -> None:
        """TC-MEM-007: Empty or whitespace-only content is rejected."""
        with pytest.raises(ValidationError):
            MemoryItem(type="core", content="")

        with pytest.raises(ValidationError):
            MemoryItem(type="core", content="   \n\t  ")

    def test_tc_mem_008_provenance_roundtrip_orm(self) -> None:
        """TC-MEM-008: Complex provenance metadata converts to/from ORM model cleanly."""
        item = MemoryItem(
            type="procedural",
            content="Workflow for building Docker images.",
            provenance={"tool": "docker_build", "params": {"tag": "latest"}, "tags": ["ops", "ci"]},
        )
        db_model = item.to_orm_model()
        assert isinstance(db_model, MemoryDBModel)
        assert db_model.provenance["tool"] == "docker_build"
        assert db_model.provenance["tags"] == ["ops", "ci"]

        restored_item = MemoryItem.from_orm_model(db_model)
        assert restored_item.provenance == item.provenance
        assert restored_item.content == item.content


# ============================================================================
# Module B: SQLite Store CRUD & Query Tests
# ============================================================================


class TestSQLiteStoreCRUD:
    """Test suite for basic database CRUD and flexible queries."""

    @pytest.mark.asyncio
    async def test_tc_store_001_initialization(self, tmp_path: Path) -> None:
        """TC-STORE-001: Store initializes cleanly and idempotently."""
        db_file = tmp_path / "init_test.db"
        store = SQLiteMemoryStore(db_url=f"sqlite+aiosqlite:///{db_file.as_posix()}")
        await store.initialize()
        assert store._initialized is True
        # Re-initialization should be idempotent
        await store.initialize()
        assert store._initialized is True
        await store.close()

    @pytest.mark.asyncio
    async def test_tc_store_002_create_memory_item(self, memory_store: SQLiteMemoryStore) -> None:
        """TC-STORE-002: Store single memory item and verify persisted fields."""
        item_create = MemoryItemCreate(
            type=MemoryType.EPISODIC.value,
            content="User said hello at 10:00 AM",
            importance=0.6,
            confidence=1.0,
            provenance={"channel": "web_chat"},
            source_type="user",
            source_id="sess_1",
        )

        stored = await memory_store.create(item_create)
        assert stored.id is not None
        assert stored.content == "User said hello at 10:00 AM"
        assert stored.importance == 0.6
        assert stored.provenance == {"channel": "web_chat"}
        assert stored.status == MemoryStatus.ACTIVE
        assert stored.version == 1

    @pytest.mark.asyncio
    async def test_tc_store_003_get_by_id(self, memory_store: SQLiteMemoryStore) -> None:
        """TC-STORE-003: Retrieve memory by ID."""
        item = await memory_store.create(
            MemoryItemCreate(type="semantic", content="Nova is an autonomous AI assistant.")
        )

        fetched = await memory_store.get(item.id)
        assert fetched is not None
        assert fetched.id == item.id
        assert fetched.content == "Nova is an autonomous AI assistant."

    @pytest.mark.asyncio
    async def test_tc_store_004_get_by_id_not_found(self, memory_store: SQLiteMemoryStore) -> None:
        """TC-STORE-004: Non-existent ID returns None."""
        fetched = await memory_store.get("non-existent-uuid")
        assert fetched is None

    @pytest.mark.asyncio
    async def test_tc_store_005_query_with_filters(self, memory_store: SQLiteMemoryStore) -> None:
        """TC-STORE-005: Query memories with composable filters."""
        await memory_store.create(
            MemoryItemCreate(type="episodic", content="Episodic event 1", source_type="user")
        )
        await memory_store.create(
            MemoryItemCreate(type="episodic", content="Episodic event 2", source_type="agent")
        )
        await memory_store.create(
            MemoryItemCreate(type="semantic", content="Semantic fact 1", source_type="user")
        )
        await memory_store.create(
            MemoryItemCreate(
                type="semantic", content="Simulated fact", is_simulation=True, source_type="user"
            )
        )

        # Filter by type
        results = await memory_store.query(type="episodic")
        assert len(results) == 2

        # Filter by source_type
        results = await memory_store.query(type="episodic", source_type="agent")
        assert len(results) == 1
        assert results[0].content == "Episodic event 2"

        # Filter by is_simulation
        sim_results = await memory_store.query(is_simulation=True)
        assert len(sim_results) == 1
        assert sim_results[0].content == "Simulated fact"

        real_results = await memory_store.query(is_simulation=False)
        assert len(real_results) == 3

    @pytest.mark.asyncio
    async def test_tc_store_006_query_importance_confidence_thresholds(
        self, memory_store: SQLiteMemoryStore
    ) -> None:
        """TC-STORE-006: Query filtering by minimum importance/confidence."""
        await memory_store.create(
            MemoryItemCreate(type="core", content="Low importance", importance=0.2, confidence=0.5)
        )
        await memory_store.create(
            MemoryItemCreate(type="core", content="Medium importance", importance=0.6, confidence=0.8)
        )
        await memory_store.create(
            MemoryItemCreate(type="core", content="High importance", importance=0.9, confidence=0.95)
        )

        high_imp = await memory_store.query(min_importance=0.6)
        assert len(high_imp) == 2
        assert {item.content for item in high_imp} == {"Medium importance", "High importance"}

        high_conf = await memory_store.query(min_confidence=0.9)
        assert len(high_conf) == 1
        assert high_conf[0].content == "High importance"

    @pytest.mark.asyncio
    async def test_tc_store_007_pagination_and_search(self, memory_store: SQLiteMemoryStore) -> None:
        """TC-STORE-007: Query pagination and text search in content."""
        for i in range(10):
            await memory_store.create(
                MemoryItemCreate(type="episodic", content=f"Message step {i} regarding deployment")
            )

        page1 = await memory_store.query(limit=4, offset=0, order_by="created_at", order_desc=False)
        assert len(page1) == 4
        assert page1[0].content == "Message step 0 regarding deployment"

        page2 = await memory_store.query(limit=4, offset=4, order_by="created_at", order_desc=False)
        assert len(page2) == 4
        assert page2[0].content == "Message step 4 regarding deployment"

        search_res = await memory_store.query(search_query="step 5")
        assert len(search_res) == 1
        assert search_res[0].content == "Message step 5 regarding deployment"

    @pytest.mark.asyncio
    async def test_tc_store_008_update_memory(self, memory_store: SQLiteMemoryStore) -> None:
        """TC-STORE-008: Update fields safely with updated_at refresh."""
        item = await memory_store.create(
            MemoryItemCreate(
                type="semantic",
                content="Initial draft knowledge",
                importance=0.4,
                provenance={"source": "v1"},
            )
        )

        updated = await memory_store.update(
            item.id,
            MemoryItemUpdate(
                content="Refined high-accuracy knowledge",
                importance=0.9,
                provenance={"editor": "agent"},
            ),
        )

        assert updated is not None
        assert updated.id == item.id
        assert updated.content == "Refined high-accuracy knowledge"
        assert updated.importance == 0.9
        assert updated.provenance["source"] == "v1"
        assert updated.provenance["editor"] == "agent"
        assert updated.version == 1

    @pytest.mark.asyncio
    async def test_tc_store_009_soft_delete_and_hard_delete(
        self, memory_store: SQLiteMemoryStore
    ) -> None:
        """TC-STORE-009: Soft delete transitions to ARCHIVED, hard delete removes row."""
        item = await memory_store.create(
            MemoryItemCreate(type="working", content="Temporary scratchpad memory")
        )

        # Soft delete
        success = await memory_store.delete(item.id, hard_delete=False)
        assert success is True

        # Should not appear in active queries
        active_items = await memory_store.query(status=MemoryStatus.ACTIVE)
        assert len(active_items) == 0

        # Should appear in query for ARCHIVED
        archived_items = await memory_store.query(status=MemoryStatus.ARCHIVED)
        assert len(archived_items) == 1
        assert archived_items[0].id == item.id

        # Hard delete
        hard_success = await memory_store.delete(item.id, hard_delete=True)
        assert hard_success is True

        # Now completely gone
        fetched = await memory_store.get(item.id)
        assert fetched is None

    @pytest.mark.asyncio
    async def test_tc_store_010_count_memories(self, memory_store: SQLiteMemoryStore) -> None:
        """TC-STORE-010: Count memories by status and type."""
        await memory_store.create(
            MemoryItemCreate(type="episodic", content="E1", status=MemoryStatus.ACTIVE)
        )
        await memory_store.create(
            MemoryItemCreate(type="episodic", content="E2", status=MemoryStatus.ACTIVE)
        )
        await memory_store.create(
            MemoryItemCreate(type="semantic", content="S1", status=MemoryStatus.ARCHIVED)
        )

        assert await memory_store.count() == 3
        assert await memory_store.count(status=MemoryStatus.ACTIVE) == 2
        assert await memory_store.count(status=MemoryStatus.ARCHIVED) == 1
        assert await memory_store.count(type="episodic") == 2
        assert await memory_store.count(type="semantic") == 1


# ============================================================================
# Module C: Versioning, Supersession & Contradiction Tests
# ============================================================================


class TestVersioningAndContradiction:
    """Test suite for memory revision lineage, supersession, and non-destructive contradiction."""

    @pytest.mark.asyncio
    async def test_tc_ver_001_supersede_memory(self, memory_store: SQLiteMemoryStore) -> None:
        """TC-VER-001: Supersede memory creates v2, marks v1 SUPERSEDED."""
        v1 = await memory_store.create(
            MemoryItemCreate(
                type="semantic",
                content="Server IP is 192.168.1.50",
                importance=0.7,
                provenance={"discovered": "scan1"},
            )
        )

        v2 = await memory_store.supersede_memory(
            old_id=v1.id,
            new_content="Server IP migrated to 192.168.1.100",
            importance=0.85,
            provenance_notes={"reason": "network migration"},
        )

        assert v2.id != v1.id
        assert v2.version == 2
        assert v2.supersedes_id == v1.id
        assert v2.content == "Server IP migrated to 192.168.1.100"
        assert v2.status == MemoryStatus.ACTIVE
        assert v2.provenance["reason"] == "network migration"
        assert v2.provenance["supersedes_info"]["prior_id"] == v1.id
        assert v2.provenance["supersedes_info"]["prior_version"] == 1

        # Check that old record is now SUPERSEDED
        v1_updated = await memory_store.get(v1.id)
        assert v1_updated is not None
        assert v1_updated.status == MemoryStatus.SUPERSEDED
        assert v1_updated.version == 1

    @pytest.mark.asyncio
    async def test_tc_ver_002_multi_hop_supersession_chain(
        self, memory_store: SQLiteMemoryStore
    ) -> None:
        """TC-VER-002: Multi-step supersession chain traceability."""
        m1 = await memory_store.create(MemoryItemCreate(type="semantic", content="Version 1 fact"))
        m2 = await memory_store.supersede_memory(old_id=m1.id, new_content="Version 2 fact")
        m3 = await memory_store.supersede_memory(old_id=m2.id, new_content="Version 3 fact")

        assert m3.version == 3
        assert m3.supersedes_id == m2.id

        chain = await memory_store.get_supersession_chain(m3.id)
        assert len(chain) == 3
        assert chain[0].id == m3.id
        assert chain[0].version == 3
        assert chain[1].id == m2.id
        assert chain[1].version == 2
        assert chain[2].id == m1.id
        assert chain[2].version == 1

    @pytest.mark.asyncio
    async def test_tc_ver_003_supersede_non_existent_record(
        self, memory_store: SQLiteMemoryStore
    ) -> None:
        """TC-VER-003: Superseding a non-existent record raises KeyError."""
        with pytest.raises(KeyError, match="Cannot supersede non-existent"):
            await memory_store.supersede_memory(
                old_id="00000000-0000-0000-0000-000000000000",
                new_content="New revision content",
            )

    @pytest.mark.asyncio
    async def test_tc_ver_004_mark_contradicted_non_destructive(
        self, memory_store: SQLiteMemoryStore
    ) -> None:
        """TC-VER-004: Mark record CONTRADICTED without deleting data."""
        item = await memory_store.create(
            MemoryItemCreate(
                type="semantic",
                content="Earth is flat according to ancient myth.",
                provenance={"source": "forum_post"},
            )
        )

        contradicted = await memory_store.mark_contradicted(
            memory_id=item.id,
            reason="Refuted by scientific consensus and satellite observations.",
            contradicted_by_id="evidence_ref_88",
            details={"confidence_drop": 1.0},
        )

        assert contradicted.status == MemoryStatus.CONTRADICTED
        assert len(contradicted.provenance["contradictions"]) == 1
        entry = contradicted.provenance["contradictions"][0]
        assert entry["reason"] == "Refuted by scientific consensus and satellite observations."
        assert entry["contradicted_by_id"] == "evidence_ref_88"

        # Verify DB still holds record
        fetched = await memory_store.get(item.id)
        assert fetched is not None
        assert fetched.content == "Earth is flat according to ancient myth."
        assert fetched.status == MemoryStatus.CONTRADICTED

    @pytest.mark.asyncio
    async def test_tc_ver_005_query_status_isolation(
        self, memory_store: SQLiteMemoryStore
    ) -> None:
        """TC-VER-005: Default query only returns ACTIVE records."""
        m_active = await memory_store.create(MemoryItemCreate(content="Active memory"))
        m_archive = await memory_store.create(
            MemoryItemCreate(content="Archived memory", status=MemoryStatus.ARCHIVED)
        )
        m_contradict = await memory_store.create(
            MemoryItemCreate(content="Contradicted memory", status=MemoryStatus.CONTRADICTED)
        )

        # Default query gets only ACTIVE
        active_results = await memory_store.query()
        assert len(active_results) == 1
        assert active_results[0].id == m_active.id

        # Query all states by passing status=None
        all_results = await memory_store.query(status=None)
        assert len(all_results) == 3


# ============================================================================
# Module D: Transactional Integrity & Rollback Tests
# ============================================================================


class TestTransactionalIntegrity:
    """Test suite for atomic transactions, batch operations, and error rollbacks."""

    @pytest.mark.asyncio
    async def test_tc_tx_001_atomic_batch_insert(self, memory_store: SQLiteMemoryStore) -> None:
        """TC-TX-001: Batch creation in a single transaction succeeds."""
        batch = [
            MemoryItemCreate(type="episodic", content=f"Batch record {i}")
            for i in range(5)
        ]

        stored_batch = await memory_store.create_many(batch)
        assert len(stored_batch) == 5
        assert await memory_store.count() == 5

    @pytest.mark.asyncio
    async def test_tc_tx_002_rollback_on_transaction_failure(
        self, memory_store: SQLiteMemoryStore
    ) -> None:
        """TC-TX-002: Unhandled exception inside transaction rolls back all pending mutations."""
        initial_count = await memory_store.count()

        with pytest.raises(RuntimeError, match="Simulated mid-transaction failure"):
            async with memory_store.transaction() as session:
                item1 = MemoryItem(type="core", content="Item 1 that should be rolled back").to_orm_model()
                session.add(item1)
                await session.flush()

                # Deliberately raise exception midway
                raise RuntimeError("Simulated mid-transaction failure")

        # Verify nothing was committed
        final_count = await memory_store.count()
        assert final_count == initial_count

    @pytest.mark.asyncio
    async def test_tc_tx_003_concurrent_read_write_safety(
        self, memory_store: SQLiteMemoryStore
    ) -> None:
        """TC-TX-003: Multiple concurrent async operations execute cleanly without lock contention."""
        async def insert_worker(worker_id: int) -> None:
            for i in range(5):
                await memory_store.create(
                    MemoryItemCreate(type="episodic", content=f"Worker {worker_id} msg {i}")
                )
                await asyncio.sleep(0.001)

        # Launch 5 concurrent workers
        await asyncio.gather(*[insert_worker(w) for w in range(5)])

        total = await memory_store.count()
        assert total == 25


# ============================================================================
# Module E: Directory Provisioning & Schema Migrations
# ============================================================================


class TestMigrationsAndDirectory:
    """Test suite for directory auto-provisioning, idempotent schema startup, and closing."""

    def test_tc_mig_001_ensure_db_directory_nested(self, tmp_path: Path) -> None:
        """TC-MIG-001: Parent directories are automatically provisioned."""
        nested_db = tmp_path / "deeply" / "nested" / "dir" / "test.db"
        assert not nested_db.parent.exists()

        ensure_db_directory(f"sqlite+aiosqlite:///{nested_db.as_posix()}")
        assert nested_db.parent.exists()
        assert nested_db.parent.is_dir()

    def test_tc_mig_001_memory_url_skipped(self) -> None:
        """TC-MIG-001: In-memory URLs do not perform filesystem operations."""
        ensure_db_directory("sqlite+aiosqlite:///:memory:")
        ensure_db_directory("sqlite:///:memory:")

    @pytest.mark.asyncio
    async def test_tc_mig_002_idempotent_schema_init(self, in_memory_store: SQLiteMemoryStore) -> None:
        """TC-MIG-002: Calling init_db multiple times does not error or drop tables."""
        await init_db(in_memory_store.engine)
        await in_memory_store.create(MemoryItemCreate(content="Survives idempotent init"))
        await init_db(in_memory_store.engine)
        assert await in_memory_store.count() == 1

    @pytest.mark.asyncio
    async def test_tc_mig_003_clean_close(self, tmp_path: Path) -> None:
        """TC-MIG-003: Clean shutdown disposes engine without unhandled warnings."""
        db_file = tmp_path / "close_test.db"
        store = SQLiteMemoryStore(db_url=f"sqlite+aiosqlite:///{db_file.as_posix()}")
        await store.initialize()
        await store.create(MemoryItemCreate(content="Test item before close"))
        await store.close()
        assert store._engine is None
        assert store._initialized is False
