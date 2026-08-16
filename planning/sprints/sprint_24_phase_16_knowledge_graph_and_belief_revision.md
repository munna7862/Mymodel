# Sprint 24: Entity-Relation Knowledge Graph, Automated Belief Revision & Conflict Resolution

## Sprint Metadata
- **Phase:** Phase 16 (Entity-Relation Knowledge Graph & Automated Belief Revision)
- **Sprint Goal:** Construct an authoritative Entity-Relationship Knowledge Graph in SQLite, extract semantic triplets from memories and web knowledge, implement a Truth Maintenance System (TMS) for automated belief revision, and resolve factual contradictions autonomously.

---

## User Stories & Acceptance Criteria

### Story 24.1: SQLite Triplet Knowledge Graph Engine
- **Description:** Implement high-performance relational graph storage in SQLite with NetworkX graph querying and vector grounding.
- **Acceptance Criteria:**
  - `KnowledgeGraphStore` manages nodes (`entities`) and directed edges (`relations`) with properties, confidence scores, temporal timestamps, and provenance links.
  - Schema defines SQLite tables `kg_entities` and `kg_relations` with foreign keys and multi-column indexes.
  - Implements subgraph extraction, k-hop neighborhood queries, and shortest-path reasoning via NetworkX bridge.
  - Integrates entity embeddings into `CPUVectorStore` for fuzzy/semantic entity resolution.

### Story 24.2: Entity-Relation Extractor & Triplet Parser
- **Description:** Automatically extract structured triplets (`Subject` $\rightarrow$ `Predicate` $\rightarrow$ `Object`) from raw memory texts and web knowledge chunks.
- **Acceptance Criteria:**
  - `EntityRelationExtractor` leverages local Dolphin 3B model with strict JSON formatting to extract canonical triplets.
  - Entity normalizer resolves aliases, acronyms, and plural variations to unified canonical entity identifiers.
  - Confidence scoring and temporal validity window assignment (`valid_from`, `valid_until`).

### Story 24.3: Truth Maintenance System (TMS) & Automated Belief Revision
- **Description:** Implement an automated belief revision engine that resolves conflicting claims and soft-deprecates superseded beliefs.
- **Acceptance Criteria:**
  - `TruthMaintenanceEngine` compares incoming facts against existing knowledge graph triplets and memory records.
  - When newer, higher-confidence evidence contradicts an older memory, marks the older belief as `status="superseded"` and logs the revision cascade to `ErrorJournal`.
  - Automatically updates hybrid retrieval filters to exclude superseded triplets from default context windows.
  - Re-evaluates dependent hypothesis nodes in `HypothesisQueue`.

### Story 24.4: Knowledge Graph Traversal, Reconciliation & CLI
- **Description:** Provide CLI subcommands for graph inspection, manual/automated belief reconciliation, and GraphML/JSON export.
- **Acceptance Criteria:**
  - `nova memory graph --entity "<name>" [--hops 2] [--format ascii|json]` displays relational subgraphs.
  - `nova memory reconcile [--dry-run]` executes full truth-maintenance audit and reports resolved conflicts.
  - Export utilities supporting standard GraphML and JSON graph exchange formats.

---

## Definition of Done (DoD)
- [ ] Pre-Development Test Cases Catalog committed to `docs/testing/test_cases_catalog_sprint_24.md`.
- [ ] Production implementation adhering to `dev-coding-standards` and strict type safety.
- [ ] Security audit verifying database transaction isolation and injection defense on entity queries.
- [ ] 100% green test pass rate on unit and integration test suites without regressions.
- [ ] Quadruple-review sign-offs completed (SDET, Dev Architect, Security Officer, Product Owner).
- [ ] Documentation, API contracts, and PR artifact committed.
