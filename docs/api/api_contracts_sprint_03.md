# Sprint 03: Memory Engine Storage Contracts & Interfaces

## Overview
This document outlines the programmatic asynchronous Python API contracts for `SQLiteMemoryStore` and associated domain models.

---

## 1. Domain Entities & Schemas

### `MemoryItem` (Authoritative Record)
```python
class MemoryItem(BaseModel):
    id: str  # UUID v4 string
    type: str  # e.g., 'episodic', 'semantic', 'procedural', 'working', 'core'
    content: str  # Textual memory body (min_length=1)
    created_at: datetime  # UTC timestamp
    updated_at: datetime  # UTC timestamp
    importance: float  # [0.0, 1.0]
    confidence: float  # [0.0, 1.0]
    provenance: Dict[str, Any]  # Origin audit trail & source metadata
    source_type: Optional[str]  # e.g., 'user', 'agent', 'system', 'tool'
    source_id: Optional[str]  # Origin message ID / run ID
    status: MemoryStatus  # ACTIVE, LOW_PRIORITY, CONSOLIDATED, SUPERSEDED, CONTRADICTED, ARCHIVED
    version: int  # Revision integer (>= 1)
    supersedes_id: Optional[str]  # UUID of prior version replaced
    is_simulation: bool  # True if generated in sandbox/simulation
```

### `MemoryItemCreate`
```python
class MemoryItemCreate(BaseModel):
    content: str
    type: str = "episodic"
    importance: float = 0.5
    confidence: float = 1.0
    provenance: Dict[str, Any] = {}
    source_type: Optional[str] = None
    source_id: Optional[str] = None
    is_simulation: bool = False
    status: MemoryStatus = MemoryStatus.ACTIVE
```

### `MemoryItemUpdate`
```python
class MemoryItemUpdate(BaseModel):
    content: Optional[str] = None
    type: Optional[str] = None
    importance: Optional[float] = None
    confidence: Optional[float] = None
    provenance: Optional[Dict[str, Any]] = None
    source_type: Optional[str] = None
    source_id: Optional[str] = None
    status: Optional[MemoryStatus] = None
    is_simulation: Optional[bool] = None
```

---

## 2. Store Method Contracts

### Core Async CRUD Operations

| Method | Signature | Description |
|---|---|---|
| `initialize()` | `async () -> None` | Idempotently provisions directories, engine, and creates schema |
| `close()` | `async () -> None` | Disposes of engine connection pools |
| `create(item)` | `async (Union[MemoryItem, MemoryItemCreate]) -> MemoryItem` | Persists a single memory record |
| `create_many(items)` | `async (Sequence[Union[MemoryItem, MemoryItemCreate]]) -> List[MemoryItem]` | Atomically commits a batch in a single transaction |
| `get(memory_id)` | `async (str) -> Optional[MemoryItem]` | Retrieves memory by ID, returns `None` if not found |
| `get_many(memory_ids)` | `async (Sequence[str]) -> List[MemoryItem]` | Batch fetches multiple memories by IDs |
| `update(memory_id, update_data)` | `async (str, Union[MemoryItemUpdate, Dict[str, Any]]) -> Optional[MemoryItem]` | Updates fields safely with timestamp refresh |
| `delete(memory_id, hard_delete=False)` | `async (str, bool) -> bool` | Soft-deletes (`ARCHIVED`) or hard-deletes row |
| `query(...)` | `async (status, type, source_type, source_id, is_simulation, min_importance, min_confidence, search_query, limit, offset, order_by, order_desc) -> List[MemoryItem]` | Flexible querying with filtering and sorting |
| `count(...)` | `async (status, type, is_simulation) -> int` | Returns total matching count |

### Versioning & Non-Destructive Contradiction

| Method | Signature | Description |
|---|---|---|
| `supersede_memory(old_id, new_content, ...)` | `async (str, str, ...) -> MemoryItem` | Atomically marks old item as `SUPERSEDED` and creates new item with $v_{\text{old}} + 1$ and `supersedes_id=old_id` |
| `mark_contradicted(memory_id, reason, ...)` | `async (str, str, Optional[str], Optional[dict]) -> MemoryItem` | Marks record as `CONTRADICTED` and appends contradiction metadata to `provenance` without deleting data |
| `get_supersession_chain(memory_id)` | `async (str) -> List[MemoryItem]` | Traces predecessor genealogy lineage backward |
