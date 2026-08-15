# Sprint 03: Test Cases Catalog — SQLite Memory Store & Authoritative Data Models

## Document Metadata
- **Sprint:** Sprint 03 (Phase 2: Hybrid Memory Engine)
- **Author:** SDET Architect
- **Target Deliverables:** `src/nova/memory/models.py`, `src/nova/memory/sqlite_store.py`, `src/nova/memory/migrations.py`, `tests/unit/test_sqlite_memory.py`
- **Quality Gate Target:** 100% Green Test Execution, 0 Flakiness, Hermetic In-Memory / Isolated Temp DB Execution.

---

## 1. Test Strategy & Architecture

The testing suite for Sprint 03 focuses on guaranteeing data integrity, atomic transactional behavior, strict schema enforcement, and non-destructive memory lifecycle state transitions within SQLite using async SQLAlchemy and aiosqlite.

### Test Isolation Principles
- **Hermetic In-Memory & Temp DB Fixtures:** All tests execute against isolated `sqlite+aiosqlite:///:memory:` or temporary disk-backed SQLite files in pytest temp directories (`tmp_path`), guaranteeing no cross-test pollution or persistent test artifacts.
- **Strict Async Event Loop Management:** All async database fixtures properly dispose of engines and sessions during teardown to prevent connection leaks.
- **Zero GPU / Live Model Dependencies:** SQLite memory store tests are 100% decoupled from LLM inference engines.

---

## 2. Test Cases Specification Matrix

### Module A: Data Models & Pydantic Validation (`src/nova/memory/models.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-MEM-001** | Valid Memory Item Instantiation | Complete valid payload with all 14 fields (`id`, `type`, `content`, `created_at`, `updated_at`, `importance`, `confidence`, `provenance`, `source_type`, `source_id`, `status`, `version`, `supersedes_id`, `is_simulation`) | Pydantic model instantiates without error; fields match exact values | Positive |
| **TC-MEM-002** | Default Field Values | Payload with only required fields (`content`, `type`) | `id` generated (UUID), `version=1`, `status=ACTIVE`, `is_simulation=False`, `importance=0.5`, `confidence=1.0`, timestamps populated | Positive |
| **TC-MEM-003** | Lifecycle State Enum Coverage | Create memory items with each state: `ACTIVE`, `LOW_PRIORITY`, `CONSOLIDATED`, `SUPERSEDED`, `CONTRADICTED`, `ARCHIVED` | All 6 enum states accepted and validated properly | Positive |
| **TC-MEM-004** | Invalid Lifecycle State Rejection | Payload with `status="INVALID_STATE"` | Pydantic validation error raised | Negative |
| **TC-MEM-005** | Importance Score Boundary Check | `importance` < 0.0 or > 1.0 (e.g. -0.1, 1.5) | Pydantic validation error raised | Boundary |
| **TC-MEM-006** | Confidence Score Boundary Check | `confidence` < 0.0 or > 1.0 (e.g. -0.5, 1.2) | Pydantic validation error raised | Boundary |
| **TC-MEM-007** | Empty Content Rejection | Payload with `content=""` or whitespace-only | Pydantic validation error raised (`min_length=1`) | Boundary |
| **TC-MEM-008** | Provenance Metadata Serialization | Complex dictionary / JSON metadata in `provenance` field | Serializes to JSON string in SQLite and deserializes to dict in Pydantic schema | Positive |

---

### Module B: SQLite Store CRUD & Query Capabilities (`src/nova/memory/sqlite_store.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-STORE-001** | Store Initialization & Schema Creation | Fresh in-memory or file database | Tables and indexes created idempotently; store is ready | Positive |
| **TC-STORE-002** | Store Single Memory Record | Valid `MemoryItem` | Record persisted to SQLite; returns stored item matching all fields | Positive |
| **TC-STORE-003** | Fetch Memory by ID (Found) | Existing memory item ID | Returns exact `MemoryItem` matching ID | Positive |
| **TC-STORE-004** | Fetch Memory by ID (Not Found) | Non-existent UUID | Returns `None` | Negative |
| **TC-STORE-005** | Query Memories with Filters | DB seeded with diverse memories (varying status, type, simulation flag, source_type) | Query by `status=ACTIVE`, `type="episodic"`, `is_simulation=False` returns only matching subset | Positive |
| **TC-STORE-006** | Query Memories by Importance / Confidence Threshold | DB seeded with importance 0.2, 0.5, 0.8 | Query with `min_importance=0.5` returns items with importance $\ge$ 0.5 | Positive |
| **TC-STORE-007** | Query Pagination & Limit | DB seeded with 10 records | Query with `limit=5, offset=0` returns 5 records; `offset=5` returns remaining 5 | Positive |
| **TC-STORE-008** | Update Memory Content & Metadata | Existing memory record updated with new content and updated importance | `content` and `importance` updated, `updated_at` refreshed, `version` unchanged | Positive |
| **TC-STORE-009** | Soft-Delete Memory (Archive) | Memory transition to `status=ARCHIVED` | Status updated to `ARCHIVED`; record remains in database | Positive |
| **TC-STORE-010** | Count Memories by Status/Type | DB seeded with 3 ACTIVE and 2 ARCHIVED items | `count_memories(status=ACTIVE)` returns 3; `count_memories()` returns 5 | Positive |

---

### Module C: Versioning, Supersession & Contradiction (`src/nova/memory/sqlite_store.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-VER-001** | Supersede Memory Record | Existing memory $M_1$ ($v1, \text{ACTIVE}$); call `supersede_memory(old_id, new_content, ...)` | $M_1$ status transitioned to `SUPERSEDED`; new memory $M_2$ created with $v2$, `supersedes_id=M1.id`, `status=ACTIVE` | Positive |
| **TC-VER-002** | Multi-hop Supersession Chain | Supersede $M_1 \rightarrow M_2 \rightarrow M_3$ | $M_1$ is `SUPERSEDED`, $M_2$ is `SUPERSEDED`, $M_3$ is `ACTIVE` with $v3$; history chain traceable via `supersedes_id` | Positive |
| **TC-VER-003** | Supersede Non-Existent Record | Call `supersede_memory` with invalid UUID | Raises `ValueError` / `KeyError` without partial mutation | Negative |
| **TC-VER-004** | Mark Memory Contradicted | Existing memory $M_1$; call `mark_contradicted(id, reason, contradicted_by_id)` | $M_1$ status transitioned to `CONTRADICTED`; contradiction reason and reference persisted in provenance; record NOT deleted | Positive |
| **TC-VER-005** | Query Excludes Contradicted / Superseded by Default | Mixed DB with `ACTIVE`, `SUPERSEDED`, `CONTRADICTED` | Default active query returns only `ACTIVE` records; explicit query allows inspection of contradicted/superseded | Positive |

---

### Module D: Transactional Integrity & Rollback Guarantees (`src/nova/memory/sqlite_store.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-TX-001** | Atomic Batch Insert (Success) | 5 valid memory items submitted in a single transaction block | All 5 records successfully committed and queryable | Positive |
| **TC-TX-002** | Atomic Batch Insert (Rollback on Mid-Batch Error) | 3 valid items + 1 invalid item (or deliberate exception thrown during transaction) | Entire transaction rolled back; 0 items persisted to SQLite | Negative / Boundary |
| **TC-TX-003** | Atomic Supersede Transaction Failure | Database failure or unhandled exception during new version creation in `supersede_memory` | Original record remains `ACTIVE`; no orphaned version created | Negative / Boundary |
| **TC-TX-004** | Concurrent Read / Write Safety | Multiple async coroutines writing and reading memory items concurrently | No database lock corruption (`database is locked` error handled gracefully via connection configuration / WAL mode) | Boundary |

---

### Module E: Directory Provisioning & Schema Migration (`src/nova/memory/migrations.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-MIG-001** | Database Parent Directory Provisioning | Target path `data/nested/test_nova.db` where parent folders do not exist | Directory tree created automatically with safe permissions; DB initialized | Positive |
| **TC-MIG-002** | Idempotent Schema Migration / Initialization | Call `init_db()` multiple times sequentially | Subsequent calls succeed without errors or table collision exceptions | Positive |
| **TC-MIG-003** | Clean Shutdown & Engine Disposal | Call `store.close()` | All pooled connections closed cleanly; no unhandled async generator or connection warnings | Positive |

---

## 3. Test Execution & Quality Gate Criteria

1. **Pass Rate:** 100% Green (0 failures, 0 skipped, 0 flaky tests).
2. **Coverage Scope:** Unit and integration coverage over all schema fields, state machines, transactions, rollbacks, and storage methods.
3. **Execution Speed:** Full SQLite test suite must execute in $< 5$ seconds locally using in-memory / temporary SQLite engines.
