# Architecture: Vector Index, Hybrid Retrieval & Memory Consolidation

## 1. Architectural Overview & Guardrails

Phase 2 Sprint 04 extends Nova's authoritative SQLite memory architecture with a lightweight, rebuildable CPU vector index, multi-factor hybrid retrieval, context token budgeting, and non-destructive memory consolidation.

### Key Architectural Invariants:
1. **SQLite Remains Authoritative:** The vector store is a derived search index. All authoritative records and provenance reside in SQLite.
2. **Zero GPU VRAM Impact:** Embedding computation executes purely on CPU, eliminating any VRAM contention with Dolphin LLM inference.
3. **Outbox Synchronization:** State transitions in SQLite automatically queue embedding events in `embedding_outbox` for continuous or batched synchronization.
4. **Full Rebuildability:** The vector index can be wiped at any point and completely restored from SQLite via `rebuild_vector_index()`.
5. **Non-Destructive Consolidation:** Consolidation does not delete source memories; it transitions them to `CONSOLIDATED`, tracks source references in provenance, and introduces a synthesized `ACTIVE` summary item.

---

## 2. Hybrid Scoring Formula

Hybrid retrieval ranks candidate memories using the multi-factor weighted combination:

$$\text{Composite Score} = \frac{w_{\text{sem}} S_{\text{sem}} + w_{\text{imp}} S_{\text{imp}} + w_{\text{rec}} S_{\text{rec}} + w_{\text{rel}} S_{\text{rel}} + w_{\text{conf}} S_{\text{conf}}}{\sum w_i}$$

- **Semantic Similarity ($S_{\text{sem}}$):** Cosine similarity between query and memory vectors mapped to $[0.0, 1.0]$.
- **Importance ($S_{\text{imp}}$):** Memory intrinsic importance score $[0.0, 1.0]$.
- **Recency ($S_{\text{rec}}$):** Continuous exponential time decay: $S_{\text{rec}} = 2^{-\Delta t / \tau_{1/2}}$.
- **Relevance ($S_{\text{rel}}$):** Lexical token overlap (Jaccard + coverage) + category affinity boost $[0.0, 1.0]$.
- **Confidence ($S_{\text{conf}}$):** Memory confidence score $[0.0, 1.0]$.

---

## 3. Data Synchronization & Outbox Flow

```mermaid
sequenceDiagram
    participant App as Nova Agent
    participant SQL as SQLite Store (Authoritative)
    participant Outbox as Embedding Outbox
    participant Vec as Vector Store (CPU)

    App->>SQL: create() / update() / supersede()
    SQL->>SQL: Persist memory in memories table
    SQL->>Outbox: Insert UPSERT / DELETE event (Atomic TX)
    SQL-->>App: Return MemoryItem

    opt Continuous or Batch Sync
        App->>SQL: sync_outbox(vector_store)
        SQL->>Outbox: Fetch PENDING items
        SQL->>Vec: add() or delete() vector
        SQL->>Outbox: Mark PROCESSED
    end

    opt Disaster Recovery / Full Rebuild
        App->>Vec: clear()
        App->>SQL: get_active_memories_for_rebuild()
        SQL-->>Vec: Bulk add_batch()
        Vec->>Vec: save() to disk
    end
```
