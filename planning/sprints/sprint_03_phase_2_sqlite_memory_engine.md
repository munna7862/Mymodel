# Sprint 03: SQLite Memory Store & Authoritative Data Models

## Sprint Metadata
* **Phase:** Phase 2 (Hybrid Memory Engine)
* **Sprint Goal:** Establish SQLite as the single authoritative source of truth for all memory records, complete with provenance metadata, lifecycle status tracking, and ACID CRUD transactions.

---

## User Stories & Acceptance Criteria

### Story 3.1: SQLite Memory Schema & Models
* **As a** System Architect,
* **I want to** define relational database schemas for memories, tags, and lifecycle states,
* **So that** every interaction, observation, and thought is persistently stored with immutable provenance.
* **Acceptance Criteria:**
  1. Schemas for `memories` table: `id`, `type`, `content`, `importance`, `confidence`, `source`, `lifecycle_status`, `created_at`, `last_accessed_at`.
  2. Support for lifecycle states: `ACTIVE`, `LOW_PRIORITY`, `CONSOLIDATED`, `SUPERSEDED`, `CONTRADICTED`, `ARCHIVED`.

### Story 3.2: Asynchronous SQLite CRUD Operations
* **As a** Developer,
* **I want to** build `SqliteMemoryStore` using SQLAlchemy and `aiosqlite`,
* **So that** the agent can execute non-blocking reads and atomic batch writes.
* **Acceptance Criteria:**
  1. Methods for `insert_memory()`, `get_memory()`, `update_status()`, and `query_by_type()`.
  2. Multi-record transactions roll back safely on failure.

---

## Dev Deliverables & File Changes
* `src/nova/memory/models.py`: SQLAlchemy / Pydantic memory schemas.
* `src/nova/memory/sqlite_store.py`: `SqliteMemoryStore` async repository.
* `data/nova.db`: SQLite database file (created automatically on startup).
* `tests/unit/test_sqlite_memory.py`: Pytest suite for memory persistence, constraints, and lifecycle transitions.

---

## Definition of Done (DoD)
- [ ] SQLite tables initialize cleanly with migration support.
- [ ] Memory CRUD and transaction rollback tested.
- [ ] 100% test pass rate.
