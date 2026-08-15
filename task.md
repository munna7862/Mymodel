# Sprint 04: Vector Index, Hybrid Retrieval & Memory Consolidation

## Sprint Metadata
- **Phase:** Phase 2 (Hybrid Memory Engine)
- **Sprint:** Sprint 04
- **Goal:** Add a CPU-based, rebuildable semantic vector index, outbox synchronization from SQLite, configurable hybrid retrieval scoring, context token budgeting, and non-destructive memory consolidation.
- **Active Branch:** `feature/sprint-04-vector-retrieval-consolidation`
- **Current Persona:** Scrum Master $\rightarrow$ SDET Architect

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-04-vector-retrieval-consolidation`
- [x] Initialize central sprint tracker `task.md` with granular sub-tasks and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [ ] Draft `docs/testing/test_cases_catalog_sprint_04.md` covering:
  - **Vector Store & CPU Embeddings:** Local CPU embedding generation (zero GPU VRAM usage), vector persistence, indexing, similarity search (cosine distance), outbox synchronization.
  - **Rebuildability & Authoritative Source:** Complete vector index wipe and rebuilding strictly from SQLite authoritative records.
  - **Hybrid Retrieval Engine:** Multi-factor scoring (semantic similarity, importance, recency, relevance/affinity, confidence) with configurable weights.
  - **Simulation Record Filtering:** Default exclusion of simulation records (`is_simulation=True`) with optional explicit inclusion toggle.
  - **Context Budgeting & Deduplication:** Strict token budget enforcement, candidate deduplication, sorting/ranking.
  - **Memory Consolidation:** Non-destructive consolidation of low-value/redundant records, lifecycle state transitions (`CONSOLIDATED`), provenance preservation.
- [ ] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [ ] **Story 4.1: Rebuildable Vector Index & Outbox Sync**
  - [ ] Implement `src/nova/memory/vector_store.py` with CPU-based embedding pipeline (FastEmbed/sentence-transformers compatible, zero GPU footprint).
  - [ ] Implement local vector storage, vector search, and SQLite outbox synchronization (`EmbeddingOutbox` / sync queue).
  - [ ] Implement `rebuild_vector_index()` to guarantee full rebuildability from SQLite authoritative records.
- [ ] **Story 4.2: Configurable Hybrid Retrieval Engine**
  - [ ] Implement `src/nova/memory/retrieval.py` with multi-factor scoring formula:
    `Score = w_sem * semantic + w_imp * importance + w_rec * recency + w_rel * relevance + w_conf * confidence`
  - [ ] Support custom configurable weights with default values (0.40, 0.20, 0.15, 0.15, 0.10).
  - [ ] Implement simulation record filtering (`is_simulation=False` by default, configurable).
- [ ] **Story 4.3: Context Budgeting & Memory Consolidation**
  - [ ] Implement `src/nova/memory/consolidation.py` for token-budget-aware candidate ranking, deduplication, and context assembly.
  - [ ] Implement non-destructive memory consolidation for low-value records preserving full provenance linkage.
  - [ ] Update `src/nova/memory/__init__.py` with all public exports.
- [ ] **Technical Documentation & Dev Review**
  - [ ] Draft `docs/api/api_contracts_sprint_04.md` and `docs/architecture/vector_retrieval_consolidation.md`.
  - [ ] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards`.

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [ ] Audit zero-GPU resource guardrail (ensuring embedding operations never allocate VRAM or interfere with LLM inference).
- [ ] Audit context token budgeting to prevent memory/context exhaustion vulnerabilities.
- [ ] Audit simulation memory isolation (preventing hallucinated/simulated artifacts from leaking into production reasoning context).
- [ ] Audit vector store file access permissions and data integrity.
- [ ] Document audit report in `docs/security/security_audit_sprint_04.md` and sign off: **APPROVED**.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [ ] Implement comprehensive unit and integration tests in `tests/unit/test_vector_retrieval.py`.
- [ ] Test CPU-only embedding generation, vector search, index wipe and rebuild from SQLite.
- [ ] Test hybrid retrieval score calculation, weight customizability, and simulation filtering.
- [ ] Test token budgeting bounds, deduplication, and non-destructive consolidation.
- [ ] Run pytest suite and verify 100% green pass rate without regressions across existing tests.
- [ ] Conduct formal **Test Automation Quality Gate Review** and submit report: **APPROVED**.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [ ] Verify all User Stories (4.1, 4.2, 4.3) against Definition of Done:
  - Vector index has zero GPU requirement.
  - Index can be deleted and rebuilt from SQLite.
  - Retrieval weights are configurable.
  - Context token budget is enforced.
  - Simulation memories are excluded by default.
  - 100% test pass rate.
- [ ] Authorize sprint release and hand off to DevOps Engineer: **APPROVED**.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [ ] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_04.md`.
- [ ] Verify clean git state with atomic conventional commit messages.
- [ ] Push `feature/sprint-04-vector-retrieval-consolidation` branch to remote origin.
- [ ] Submit GitHub Pull Request summary for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 04 initialized on branch `feature/sprint-04-vector-retrieval-consolidation`. Please draft the Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_04.md`. | Pending |

---

## Definition of Done (DoD) Checklist
- [ ] Vector index has zero GPU requirement.
- [ ] Index can be deleted and rebuilt from SQLite.
- [ ] Retrieval weights are configurable.
- [ ] Context token budget is enforced.
- [ ] Simulation memories are excluded by default.
- [ ] 100% pytest pass rate across all new and existing test suites.
- [ ] Quadruple-review sign-offs complete (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [ ] Feature branch pushed to GitHub with PR artifact drafted.
