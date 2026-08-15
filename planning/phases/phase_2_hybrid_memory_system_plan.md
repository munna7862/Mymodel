# Phase 2 Plan: Hybrid Memory Engine

## 1. Executive Objective

Implement persistent memory using SQLite as the authoritative store and a local vector index as a rebuildable semantic retrieval accelerator.

## 2. Architecture

```text
Experience
   │
   ▼
Memory Classifier
   │
   ├──────────────► SQLite
   │                 authoritative
   │
   └──────────────► Vector Index
                     rebuildable
```

SQLite is the source of truth. The vector index must never be the only copy.

## 3. Memory Types

- Working
- Episodic
- Semantic
- Procedural
- Social
- Dream/Simulation
- Error
- Thought

Dream and simulation records must carry explicit isolation metadata.

## 4. Data Model

Every persistent memory should include:

```text
id
type
content
created_at
updated_at
importance
confidence
provenance
source_type
source_id
status
version
supersedes_id
is_simulation
```

Add lifecycle events rather than silently overwriting history.

## 5. Vector Layer

Start with a CPU embedding provider.

Candidate:

- `all-MiniLM-L6-v2`
- `nomic-embed-text` through Ollama if benchmarking justifies it

Choose one after measuring:

- embedding latency;
- RAM;
- disk;
- retrieval quality.

Do not make the choice architectural.

## 6. SQLite/Vector Consistency

Use an outbox or synchronization table:

```text
SQLite memory write
       │
       ▼
embedding_outbox
       │
       ▼
vector index worker
       │
       ▼
indexed=true
```

If the vector index is deleted or corrupted, rebuild it from SQLite.

## 7. Retrieval

Initial score:

```text
Score =
  0.40 semantic similarity
+ 0.20 importance
+ 0.15 recency
+ 0.15 relevance/affinity
+ 0.10 confidence
```

Make weights configuration-driven.

Do not claim that these weights are optimal. Phase 11 may tune them against a fixed evaluation set.

## 8. Context Budget

Memory retrieval must be token-budget aware.

Pipeline:

```text
retrieve candidates
  ↓
rank
  ↓
deduplicate
  ↓
budget
  ↓
inject
```

The 2048/4096 Phase 0 operating target must not be exceeded accidentally.

## 9. Sprint 3A

- SQLAlchemy models;
- migrations/schema versioning;
- CRUD;
- lifecycle events;
- provenance.

## 10. Sprint 3B

- embedding provider;
- vector index;
- SQLite-to-vector outbox;
- rebuild command.

## 11. Sprint 4A

- hybrid retrieval;
- ranking;
- context budgeting;
- memory filters.

## 12. Sprint 4B

- consolidation;
- decay;
- simulation isolation;
- restart/rebuild tests.

## 13. Acceptance Gate

- [ ] Memories survive restart.
- [ ] Vector index can be rebuilt entirely from SQLite.
- [ ] Retrieval ranking is deterministic for a fixed dataset.
- [ ] Simulation records are excluded by default.
- [ ] Context budget is enforced.
- [ ] Contradictory versions can coexist without destructive overwrite.
- [ ] 100% Phase 2 tests pass.
