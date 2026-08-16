# Sprint 24: Entity-Relation Knowledge Graph, Automated Belief Revision & Conflict Resolution

## Sprint Metadata
- **Phase:** Phase 16 (Entity-Relation Knowledge Graph & Automated Belief Revision)
- **Sprint:** Sprint 24
- **Goal:** Construct an authoritative Entity-Relationship Knowledge Graph in SQLite, extract semantic triplets from memories and web knowledge, implement a Truth Maintenance System (TMS) for automated belief revision, and resolve factual contradictions autonomously.
- **Active Branch:** `feature/sprint-24-entity-relation-knowledge-graph-and-belief-revision`
- **Pull Request:** TBD (Pending Phase 7)
- **Status:** IN PROGRESS (Phase 1 Complete -> Phase 2 Handed Off)

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-24-entity-relation-knowledge-graph-and-belief-revision`
- [x] Review Sprint 24 Master Plan in `planning/sprints/sprint_24_phase_16_knowledge_graph_and_belief_revision.md`
- [x] Initialize central sprint tracker `task.md` with granular stories, components, and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Pre-Development Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [x] Draft `docs/testing/test_cases_catalog_sprint_24.md` covering:
  - **Story 24.1: SQLite Triplet Knowledge Graph Engine:**
    - SQLite schema (`kg_entities`, `kg_relations`), foreign keys, constraints, and multi-column indexes.
    - CRUD operations for entities and directed relation edges with metadata, timestamps, and confidence scores.
    - NetworkX bridge for k-hop neighborhood extraction, shortest path, and subgraph queries.
    - Vector store grounding integration for semantic entity similarity.
  - **Story 24.2: Entity-Relation Extractor & Triplet Parser:**
    - Strict JSON triplet extraction (`Subject` -> `Predicate` -> `Object`) from raw memory and web text.
    - Canonical entity normalization (alias, acronym, case, and plural deduplication).
    - Confidence scoring and temporal validity window assignment (`valid_from`, `valid_until`).
  - **Story 24.3: Truth Maintenance System (TMS) & Automated Belief Revision:**
    - Contradiction & conflict detection between incoming triplets and existing beliefs.
    - Belief revision cascade marking superseded/contradicted records (`status="superseded"`).
    - `ErrorJournal` logging for audit trails and belief revision history.
    - Exclusion of superseded triplets in hybrid retrieval and `HypothesisQueue` re-evaluation triggers.
  - **Story 24.4: Knowledge Graph Traversal, Reconciliation & CLI:**
    - CLI subcommands: `nova memory graph` (ASCII & JSON view), `nova memory reconcile` (audit & resolve).
    - GraphML and JSON export/import utilities.
- [x] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [/] **Story 24.1: SQLite Triplet Knowledge Graph Engine**
  - [ ] Update `src/nova/memory/models.py` with `EntityDBModel`, `RelationDBModel`, Pydantic models `EntityNode`, `RelationEdge`, `KnowledgeGraphQuery`.
  - [ ] Implement `src/nova/memory/knowledge_graph.py` (`KnowledgeGraphStore`, SQLite storage, NetworkX graph bridge, k-hop queries, path search, vector grounding).
- [ ] **Story 24.2: Entity-Relation Extractor & Triplet Parser**
  - [ ] Implement `src/nova/memory/triplet_extractor.py` (`EntityRelationExtractor`, `CanonicalEntityNormalizer`, triplet schemas, temporal validity window parser).
- [ ] **Story 24.3: Truth Maintenance System (TMS) & Automated Belief Revision**
  - [ ] Implement `src/nova/memory/truth_maintenance.py` (`TruthMaintenanceEngine`, `BeliefConflict`, `RevisionAction`, `ContradictionDetector`, `ErrorJournal` logging, `HypothesisQueue` integration).
- [ ] **Story 24.4: Knowledge Graph Traversal, Reconciliation & CLI**
  - [ ] Update `src/nova/cli/main.py` with `nova memory graph` and `nova memory reconcile` subcommands.
  - [ ] Implement GraphML and JSON export/import helpers in `src/nova/memory/knowledge_graph.py`.
  - [ ] Update `src/nova/memory/__init__.py` exposing knowledge graph and belief revision components.
- [ ] **Technical Documentation & Dev Review**
  - [ ] Draft `docs/api/api_contracts_sprint_24.md` and `docs/architecture/knowledge_graph_and_belief_revision.md`.
  - [ ] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards`.

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [ ] Audit SQL injection and parameter sanitization across dynamic graph queries and relation filters.
- [ ] Audit prompt injection resistance and boundary validation in LLM-driven triplet extraction.
- [ ] Audit truth-maintenance authorization, revision cascade immutability, and transactional integrity.
- [ ] Document audit findings in `docs/security/security_audit_sprint_24.md` and issue security clearance.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [ ] Implement comprehensive unit tests in `tests/unit/test_knowledge_graph.py`, `tests/unit/test_triplet_extractor.py`, `tests/unit/test_truth_maintenance.py`.
- [ ] Implement integration tests in `tests/integration/test_knowledge_graph_pipeline.py` and `tests/unit/test_cli_memory_graph.py`.
- [ ] Verify 100% test pass rate across entire repository test suite without regressions.
- [ ] Conduct formal **Test Automation Quality Gate Review** and produce `docs/testing/qa_review_sprint_24.md`.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [ ] Validate all User Stories (24.1 - 24.4) against Definition of Done:
  - Relational SQLite knowledge graph with NetworkX querying and vector grounding.
  - Entity-relation extractor with canonical normalization and temporal windows.
  - Truth Maintenance System with belief revision cascade, `superseded` marking, and `ErrorJournal` logging.
  - CLI commands `nova memory graph` and `nova memory reconcile` functional with ASCII/JSON output.
  - 100% green test report.
- [ ] Authorize sprint release and submit review: `docs/product/po_acceptance_review_sprint_24.md`.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [ ] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_24.md`.
- [ ] Verify clean git state with atomic conventional commit messages.
- [ ] Push `feature/sprint-24-entity-relation-knowledge-graph-and-belief-revision` branch to remote origin.
- [ ] Submit GitHub Pull Request summary for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 24 kicked off on branch `feature/sprint-24-entity-relation-knowledge-graph-and-belief-revision`. Central tracker initialized in `task.md`. Please draft Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_24.md`. | RESOLVED — Test Cases Catalog committed. |
| 2 | SDET Architect | Dev Architect | Test Cases Catalog verified and committed in `docs/testing/test_cases_catalog_sprint_24.md`. Ready for production implementation of Stories 24.1 through 24.4. | IN PROGRESS |

---

## Definition of Done (DoD) Checklist
- [ ] Pre-Development Test Cases Catalog committed to `docs/testing/test_cases_catalog_sprint_24.md`.
- [ ] All 4 User Stories (24.1 to 24.4) fully implemented and type-checked with strict Pydantic schemas.
- [ ] Security & Safety Audit completed with 0 vulnerabilities and transactional integrity verified.
- [ ] 100% test pass rate across unit and integration suites without regressions.
- [ ] Quadruple-review sign-offs completed (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [ ] Feature branch pushed to remote with formal PR opened on GitHub.
