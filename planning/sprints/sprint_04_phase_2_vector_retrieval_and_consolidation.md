# Sprint 04: Vector Embeddings & 5-Factor Weighted Retrieval

## Sprint Metadata
* **Phase:** Phase 2 (Hybrid Memory Engine)
* **Sprint Goal:** Build the ChromaDB vector index with CPU-based embeddings and implement the 5-factor weighted memory retrieval formula.

---

## User Stories & Acceptance Criteria

### Story 4.1: CPU-Optimized Vector Index
* **As a** System,
* **I want to** generate local vector embeddings via FastEmbed/all-MiniLM-L6-v2 on CPU,
* **So that** semantic search runs fast without competing for the 6GB GPU VRAM needed for Dolphin 3B.
* **Acceptance Criteria:**
  1. ChromaDB collection auto-syncs with SQLite writes.
  2. Embeddings computed on CPU.

### Story 4.2: 5-Factor Weighted Retrieval Engine
* **As an** Agent Core,
* **I want to** rank memories using the 5-factor scoring formula:
  $$\text{Score} = 0.40(\text{Sim}) + 0.20(\text{Imp}) + 0.15(\text{Rec}) + 0.15(\text{Rel}) + 0.10(\text{Conf})$$
* **So that** only the most contextually relevant, accurate memories fill the prompt context window.
* **Acceptance Criteria:**
  1. Formula weights are configurable in `config/memory.yaml`.
  2. Returned context stays within strict token budget limits.

### Story 4.3: Memory Consolidation Engine
* **As a** Background Task,
* **I want to** consolidate low-importance short-term logs into concise semantic facts,
* **So that** memory growth remains sustainable over long runtimes.

---

## Dev Deliverables & File Changes
* `src/nova/memory/vector_store.py`: ChromaDB vector manager.
* `src/nova/memory/retrieval.py`: `HybridMemoryRetriever` implementation.
* `src/nova/memory/consolidation.py`: `MemoryConsolidator` background engine.
* `tests/unit/test_vector_retrieval.py`: Retrieval scoring and ranking unit tests.

---

## Definition of Done (DoD)
- [ ] Semantic vector search functioning with zero GPU VRAM impact.
- [ ] 5-factor scoring validated with unit tests.
- [ ] 100% green test suite.
