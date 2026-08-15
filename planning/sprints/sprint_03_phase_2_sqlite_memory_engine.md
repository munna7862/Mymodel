# Sprint 03: SQLite Memory Store & Authoritative Data Models

## Sprint Metadata
- **Phase:** Phase 2 (Hybrid Memory Engine)
- **Sprint Goal:** Establish SQLite as the authoritative memory store with provenance, versioning and lifecycle state.

## User Stories & Acceptance Criteria

### Story 3.1: Authoritative Memory Schema
Every persistent memory should support:
- `id`
- `type`
- `content`
- `created_at`
- `updated_at`
- `importance`
- `confidence`
- `provenance`
- `source_type`
- `source_id`
- `status`
- `version`
- `supersedes_id`
- `is_simulation`

Lifecycle states may include:
`ACTIVE`, `LOW_PRIORITY`, `CONSOLIDATED`, `SUPERSEDED`, `CONTRADICTED`, `ARCHIVED`.

### Story 3.2: Transactional Store
Implement async SQLAlchemy/aiosqlite CRUD with migration support and safe multi-record transactions.

## Dev Deliverables
- `src/nova/memory/models.py`
- `src/nova/memory/sqlite_store.py`
- migration/schema management
- `data/nova.db`
- `tests/unit/test_sqlite_memory.py`

## Definition of Done
- [ ] SQLite is the source of truth.
- [ ] Provenance/version metadata is persisted.
- [ ] Contradictory records are not destructively overwritten.
- [ ] Transaction rollback is tested.
- [ ] Migration path is tested.
- [ ] 100% test pass rate.
