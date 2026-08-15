# Sprint 04: Test Cases Catalog — Vector Index, Hybrid Retrieval & Memory Consolidation

## Document Metadata
- **Sprint:** Sprint 04 (Phase 2: Hybrid Memory Engine)
- **Author:** SDET Architect
- **Target Deliverables:** 
  - `src/nova/memory/vector_store.py`
  - `src/nova/memory/retrieval.py`
  - `src/nova/memory/consolidation.py`
  - `tests/unit/test_vector_retrieval.py`
- **Quality Gate Target:** 100% Green Test Execution, 0 Flakiness, Zero GPU Allocation, Full Rebuildability.

---

## 1. Test Strategy & Architectural Isolation

The test suite for Sprint 04 enforces mathematical correctness, CPU-only execution guarantees, zero-GPU resource isolation, deterministic hybrid scoring, token budget enforcement, and non-destructive memory consolidation.

### Key Quality Assertions:
1. **Zero GPU VRAM Mandate:** Embedding operations and vector searches must execute strictly on CPU (e.g. lightweight CPU embedding provider/fallback and cosine similarity), ensuring zero VRAM allocation or contention with Dolphin GPU inference.
2. **Authoritative State & Rebuildability:** SQLite remains the sole authoritative persistence layer. Vector index files must be completely deletable and fully rebuildable via `rebuild_vector_index(sqlite_store, vector_store)`.
3. **Outbox Synchronization:** Writes in SQLite must reliably generate embedding outbox entries (`embedding_outbox`) and synchronize into the vector store.
4. **Deterministic Multi-Factor Scoring:** Hybrid score calculation must strictly match:
   $$\text{Score} = w_{\text{sem}} \cdot S_{\text{sem}} + w_{\text{imp}} \cdot S_{\text{imp}} + w_{\text{rec}} \cdot S_{\text{rec}} + w_{\text{rel}} \cdot S_{\text{rel}} + w_{\text{conf}} \cdot S_{\text{conf}}$$
   Default weights: `w_sem=0.40, w_imp=0.20, w_rec=0.15, w_rel=0.15, w_conf=0.10`.
5. **Simulation Memory Isolation:** Simulation records (`is_simulation=True`) are excluded by default in retrieval unless explicitly requested.
6. **Token Context Budgeting:** Budget limits (e.g. 500 tokens) must strictly constrain the returned memory items without arbitrary truncation or missing essential provenance.
7. **Non-Destructive Consolidation:** Consolidation merges low-value/redundant records into a consolidated summary item, marks the source memories as `CONSOLIDATED`, and preserves full provenance chains.

---

## 2. Test Cases Specification Matrix

### Module A: CPU-Based Vector Store & Embeddings (`src/nova/memory/vector_store.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-VEC-001** | CPU Embedding Generation | Text strings provided to CPU embedding engine | Generates normalized dense vector embeddings with consistent dimensions; zero GPU/CUDA calls | Positive |
| **TC-VEC-002** | Add / Index Single Memory Vector | Valid memory ID, content, and metadata | Vector added to index and queryable by similarity | Positive |
| **TC-VEC-003** | Batch Vector Upsert | Batch of 10 memory vectors | All vectors indexed; vector count matches 10 | Positive |
| **TC-VEC-004** | Vector Cosine Similarity Search | Query vector vs indexed vectors with known semantic relations | Returns top-$k$ nearest neighbors ranked by descending cosine similarity | Positive |
| **TC-VEC-005** | Vector Index Persistence & Reload | Index saved to disk path, reloaded in fresh instance | Reloaded vector index returns identical search results | Positive |
| **TC-VEC-006** | Vector Deletion on Memory Archival/Removal | Remove vector by memory ID | Memory vector removed from index; subsequent search excludes deleted vector | Positive |
| **TC-VEC-007** | Search with Empty Index | Query against empty vector store | Returns empty list gracefully without exception | Boundary |

---

### Module B: Outbox Synchronization & Rebuildability (`src/nova/memory/vector_store.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-SYNC-001** | Outbox Record Creation on SQLite Write | Create new memory in `SQLiteMemoryStore` | Outbox entry queued/tracked for pending vector embedding | Positive |
| **TC-SYNC-002** | Outbox Drain & Synchronization | Pending outbox records synchronized to Vector Store | Vectors added to index; outbox marked processed/completed | Positive |
| **TC-SYNC-003** | Total Vector Index Wipe & Rebuild | Vector index file physically deleted; call `rebuild_vector_index(sqlite_store, vector_store)` | All active memories from SQLite re-embedded and indexed; search operates identically to pre-wipe state | Positive |
| **TC-SYNC-004** | Rebuild Filters Non-Active Memories | SQLite contains `ACTIVE`, `SUPERSEDED`, `ARCHIVED`, `CONSOLIDATED` | Vector index rebuild only indexes active/eligible memories | Positive |
| **TC-SYNC-005** | Rebuild Idempotence | Execute `rebuild_vector_index` twice sequentially | Resulting index has exact count and no duplicate vectors | Positive |

---

### Module C: Hybrid Retrieval Scoring Engine (`src/nova/memory/retrieval.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-RET-001** | Default Hybrid Scoring Formula | Query text, candidates with varying similarity, importance, recency, relevance, confidence | Weighted score calculated exactly matching default weights (0.40, 0.20, 0.15, 0.15, 0.10); sorted descending | Positive |
| **TC-RET-002** | Custom Score Weights Configuration | Custom weights provided (e.g. `w_sem=0.8, w_imp=0.1, w_rec=0.05, w_rel=0.05, w_conf=0.0`) | Scored and ranked according to custom weights; weights normalized if required | Positive |
| **TC-RET-003** | Recency Decay Calculation | Records created at varying timestamps (now, 1 day ago, 30 days ago) | Recency score decays monotonically with time elapsed | Positive |
| **TC-RET-004** | Relevance / Affinity Scoring | Memory items with matching tags/keywords/domain vs non-matching | Matching domain/tag items receive elevated relevance score | Positive |
| **TC-RET-005** | Negative & Zero Weight Handling | Custom configuration with 0.0 weights for specific factors | Validated; factors with 0.0 weight do not contribute to final ranking | Boundary |

---

### Module D: Simulation Isolation & Context Budgeting (`src/nova/memory/retrieval.py`, `src/nova/memory/consolidation.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-ISO-001** | Simulation Memories Excluded by Default | DB contains both standard and `is_simulation=True` memories matching query | Retrieved results contain ONLY non-simulation records | Positive |
| **TC-ISO-002** | Explicit Simulation Memory Retrieval | Retrieval requested with `include_simulation=True` | Results include both standard and simulated memories with proper simulation metadata | Positive |
| **TC-BUD-001** | Context Token Budget Enforcement | 10 matching memories totaling 2,000 tokens; budget = 500 tokens | Top-ranked items returned whose cumulative token count $\le$ 500 tokens; no overflow | Positive |
| **TC-BUD-002** | Candidate Deduplication | Multiple memories with identical or near-duplicate content | Redundant candidates deduplicated; highest scoring representative retained | Positive |
| **TC-BUD-003** | Zero / Negative Token Budget Handling | Budget $\le$ 0 | Raises `ValueError` or returns empty list with validation error | Boundary |

---

### Module E: Non-Destructive Memory Consolidation (`src/nova/memory/consolidation.py`)

| Test ID | Test Scenario | Input / Precondition | Expected Result | Type |
|---|---|---|---|---|
| **TC-CON-001** | Consolidate Low-Priority Memories | 3 related low-priority records ($M_1, M_2, M_3$); trigger consolidation | Source records transitioned to `status=CONSOLIDATED`; new consolidated memory $M_{\text{summary}}$ created linking source IDs in provenance | Positive |
| **TC-CON-002** | Provenance Preservation during Consolidation | Consolidated record created | Provenance includes exact source IDs, consolidation timestamp, and consolidation method | Positive |
| **TC-CON-003** | Non-Destructive Invariant Check | Inspect SQLite database after consolidation | Original source records $M_1, M_2, M_3$ still physically exist with full content intact | Positive |
| **TC-CON-004** | Consolidation of Empty / Single Item | Attempt consolidation with 0 or 1 item | Handled gracefully without creating redundant summaries | Boundary |

---

## 3. Test Automation Quality Gate Criteria

1. **Pass Rate:** 100% Green (0 failures, 0 skipped, 0 flaky tests).
2. **Zero GPU Usage:** All tests pass on standard CPU-only runners.
3. **Execution Speed:** Fast execution ($< 10$ seconds total for all memory test suites).
4. **Coverage:** Comprehensive coverage across vector index, outbox, hybrid scoring, context budgeting, and consolidation.
