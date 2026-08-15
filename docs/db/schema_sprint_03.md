# Sprint 03: Authoritative Database Schema Documentation

## Database Metadata
- **Engine:** SQLite (via SQLAlchemy 2.0 async + aiosqlite)
- **Default File Location:** `data/nova.db` (Auto-provisioned)
- **Concurrency & WAL Mode:** Enabled via `PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON; PRAGMA synchronous = NORMAL; PRAGMA busy_timeout = 5000;`

---

## 1. Table Schema: `memories`

The `memories` table serves as the single authoritative source of truth for all persistent agent memories across episodes, semantic reflections, and procedural observations.

```sql
CREATE TABLE memories (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    type VARCHAR(64) NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    importance FLOAT NOT NULL DEFAULT 0.5,
    confidence FLOAT NOT NULL DEFAULT 1.0,
    provenance TEXT NOT NULL DEFAULT '{}',
    source_type VARCHAR(64),
    source_id VARCHAR(128),
    status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
    version INTEGER NOT NULL DEFAULT 1,
    supersedes_id VARCHAR(36),
    is_simulation BOOLEAN NOT NULL DEFAULT 0,
    CONSTRAINT chk_memory_importance_range CHECK (importance >= 0.0 AND importance <= 1.0),
    CONSTRAINT chk_memory_confidence_range CHECK (confidence >= 0.0 AND confidence <= 1.0),
    CONSTRAINT chk_memory_version_positive CHECK (version >= 1),
    FOREIGN KEY(supersedes_id) REFERENCES memories(id) ON DELETE SET NULL
);
```

---

## 2. Indices & Query Optimization

| Index Name | Columns Indexed | Optimization Target |
|---|---|---|
| `ix_memories_type` | `type` | Fast lookups by memory domain (episodic, semantic, procedural) |
| `ix_memories_created_at` | `created_at` | Chronological sorting and timeline reconstruction |
| `ix_memories_status` | `status` | Rapid filtering of active vs archived/contradicted records |
| `ix_memories_status_type` | `status, type` | Compound filtering for active categorized context assembly |
| `ix_memories_importance_created` | `importance, created_at` | Salience retrieval prioritization |
| `ix_memories_supersedes_id` | `supersedes_id` | Version lineage and supersession chain traversal |
| `ix_memories_source_type` | `source_type` | Provenance isolation by source entity |
| `ix_memories_source_id` | `source_id` | Provenance isolation by origin interaction |
| `ix_memories_is_simulation` | `is_simulation` | Sandbox vs production memory boundary queries |

---

## 3. Memory Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> ACTIVE: Created (v1)
    ACTIVE --> LOW_PRIORITY: Deprioritized by Decay / Frequency
    LOW_PRIORITY --> ACTIVE: Recalled / Reinforced
    ACTIVE --> CONSOLIDATED: Abstracted into High-Level Semantic Memory
    ACTIVE --> SUPERSEDED: Updated with newer version (v2+ links supersedes_id)
    ACTIVE --> CONTRADICTED: Flagged as factually inaccurate / refuted (Audit preserved)
    ACTIVE --> ARCHIVED: Soft-deleted by user / cleanup routine
    LOW_PRIORITY --> ARCHIVED: Evicted from active recall set
    CONTRADICTED --> ARCHIVED: Manually purged to cold archive
    ARCHIVED --> [*]
```

### State Semantics
- **`ACTIVE`**: Readily available for context window injection, reasoning, and recall.
- **`LOW_PRIORITY`**: Subordinate salience, considered only when primary context is sparse.
- **`CONSOLIDATED`**: Distilled into high-level semantic knowledge; raw episodic detail retained.
- **`SUPERSEDED`**: Replaced by a higher revision (`version + 1`). Preserved for immutable history.
- **`CONTRADICTED`**: Marked false or obsolete with explicit provenance reasons; never silently deleted.
- **`ARCHIVED`**: Soft-deleted; excluded from standard queries unless explicitly requested.
