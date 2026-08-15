# Sprint 04: Vector Index, Hybrid Retrieval & Memory Consolidation

## Sprint Metadata
- **Phase:** Phase 2 (Hybrid Memory Engine)
- **Sprint Goal:** Add a CPU-based, rebuildable semantic index and token-budget-aware hybrid retrieval.

## User Stories & Acceptance Criteria

### Story 4.1: Rebuildable Vector Index
Use CPU embeddings to avoid competing with Dolphin GPU inference.

Preferred initial candidate:
`all-MiniLM-L6-v2` via FastEmbed/sentence-transformers-compatible local tooling.

SQLite remains authoritative. Implement an outbox/synchronization path:

```text
SQLite write → embedding_outbox → vector index
```

A vector index must be fully rebuildable from SQLite.

### Story 4.2: Hybrid Retrieval
Initial configurable score:

```text
0.40 semantic similarity
+0.20 importance
+0.15 recency
+0.15 relevance/affinity
+0.10 confidence
```

Weights are starting values, not proven optimum values.

### Story 4.3: Context Budgeting & Consolidation
- rank candidates;
- deduplicate;
- filter simulation records by default;
- enforce token budget;
- consolidate low-value records without destroying provenance.

## Dev Deliverables
- `src/nova/memory/vector_store.py`
- `src/nova/memory/retrieval.py`
- `src/nova/memory/consolidation.py`
- `tests/unit/test_vector_retrieval.py`
- vector rebuild command/test fixture

## Definition of Done
- [ ] Vector index has zero GPU requirement.
- [ ] Index can be deleted and rebuilt from SQLite.
- [ ] Retrieval weights are configurable.
- [ ] Context token budget is enforced.
- [ ] Simulation memories are excluded by default.
- [ ] 100% green test suite.
