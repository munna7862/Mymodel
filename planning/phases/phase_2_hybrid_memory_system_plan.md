# Phase 2 Plan: Hybrid Memory Engine (SQLite + Vector Store)

## 1. Executive Objective
Implement Project NOVA's persistent, dual-tier memory system using SQLite as the authoritative source of truth (metadata, lifecycle, timestamps, provenance) and ChromaDB/FAISS for semantic similarity search with a 5-factor weighted retrieval algorithm.

---

## 2. Technical Architecture & Memory Tiers
```text
                       EXPERIENCE / USER INPUT
                                 │
                                 ▼
                     MEMORY CLASSIFIER & WRITER
                                 │
                 ┌───────────────┴───────────────┐
                 ▼                               ▼
       SQLITE DATABASE                   VECTOR STORE
     (Authoritative Truth)             (Semantic Index)
  ├── id, type, content             ├── embedding vector
  ├── importance, confidence        └── memory_id reference
  ├── provenance, source                         │
  └── lifecycle status                           │
                 │                               │
                 └───────────────┬───────────────┘
                                 ▼
                     5-FACTOR HYBRID RETRIEVER
            (Similarity, Importance, Recency, Affinity, Confidence)
```

### Memory Types Supported:
* **Working Memory:** Current context buffer.
* **Episodic Memory:** Specific interactions and observed events.
* **Semantic Memory:** Verified facts and concepts.
* **Procedural Memory:** Step-by-step tool and operational workflows.
* **Social Memory:** User preferences and interaction style.
* **Dream Memory:** Simulation records strictly segregated from reality.

---

## 3. Scope & Deliverables
1. **SQLite Storage Engine (`src/nova/memory/sqlite_store.py`):**
   * SQLAlchemy / aiosqlite schemas for memories, memory tags, and lifecycle events (`ACTIVE`, `CONSOLIDATED`, `SUPERSEDED`, `ARCHIVED`).
   * ACID transactions for atomic multi-entry writes.
2. **Vector Indexing (`src/nova/memory/vector_store.py`):**
   * Lightweight local embeddings (`all-MiniLM-L6-v2` or `nomic-embed-text` via Ollama/FastEmbed) running on CPU to preserve 6GB GPU VRAM.
   * Auto-sync pipeline between SQLite writes and ChromaDB index.
3. **5-Factor Weighted Retrieval (`src/nova/memory/retrieval.py`):**
   * Formula: $\text{Score} = 0.40(\text{Sim}) + 0.20(\text{Imp}) + 0.15(\text{Rec}) + 0.15(\text{Rel}) + 0.10(\text{Conf})$.
4. **Memory Consolidation & Decay (`src/nova/memory/consolidation.py`):**
   * Background task summarizing short-term logs into consolidated semantic facts.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] Memories persist across server restarts in SQLite.
- [ ] ChromaDB/FAISS correctly recalls semantic matches (e.g. querying "favorite programming language" returns past stored preference).
- [ ] Simulation memories are strictly tagged and do not leak into factual queries without explicit simulation flag.
- [ ] Retrieval respects the 2048/4096 context token limit.
- [ ] 100% test pass rate for memory CRUD, retrieval scoring, and consolidation.
