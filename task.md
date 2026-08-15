# Sprint 09: Dream Generator & Simulation Isolation

## Sprint Metadata
- **Phase:** Phase 5 (Dream & Simulation Engine)
- **Sprint:** Sprint 09
- **Goal:** Build bounded counterfactual simulation with database-level isolation. Generate bounded what-if scenarios from selected memory concepts and novelty seeds (`max_tokens = 3000`), enforce simulation metadata (`is_simulation = true`, `status = SIMULATION`, `dream_id`, `parent_memory_refs`), and enforce database/retrieval isolation guardrails that prevent simulation-to-verified contamination and exclude simulations from factual retrieval by default.
- **Active Branch:** `feature/sprint-09-dream-generator-simulation-isolation`
- **Current Persona:** Scrum Master → SDET Architect (Handoff)

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-09-dream-generator-simulation-isolation`
- [x] Initialize central sprint tracker `task.md` with granular sub-tasks, circuit breakers, and acceptance criteria
- [/] Formally hand off sprint execution to SDET Architect for Pre-Development Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [ ] Draft `docs/testing/test_cases_catalog_sprint_09.md` covering:
  - **Dream Scenario Generation:** Generation from memory concepts and novelty seeds; token budget enforcement (`max_tokens <= 3000`).
  - **Simulation Tagging & Metadata Contract:** Verification that 100% of dream records contain `is_simulation = true`, `status = "SIMULATION"`, `dream_id`, and valid `parent_memory_refs`.
  - **Bounded Simulation Execution:** Simulation state transitions, counterfactual branching, step limits, and timeout circuit breakers.
  - **Database-Level Isolation Guardrails:** Storage layer rejection when attempting to write/persist simulation records directly as `VERIFIED` or into factual storage without verification.
  - **Factual Retrieval Isolation:** Default retrieval exclusion (`include_simulations = false`), explicit opt-in querying, and zero contamination in standard memory lookups.
  - **Hypothesis Formulation & Boundary Enforcement:** Verifying that dream insights produce `HYPOTHESIS` candidates only and never directly alter core beliefs, identity, or verified facts.
- [ ] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [ ] **Story 9.1: Dream Scenario Generator & Bounded Simulator**
  - [ ] Implement `src/nova/dreams/generator.py` featuring:
    - Pydantic models for `NoveltySeed`, `DreamPrompt`, `DreamScenario`, `DreamMetadata`, and `DreamGenerationConfig`.
    - `DreamScenarioGenerator`: Generates bounded what-if scenarios from memory concepts and novelty seeds with strict token budget cap (`max_tokens = 3000`).
    - Enforce mandatory simulation tags (`is_simulation = true`, `status = SIMULATION`, `dream_id`, `parent_memory_refs`).
  - [ ] Implement `src/nova/dreams/simulator.py` featuring:
    - Pydantic models for `SimulationStep`, `SimulationState`, `SimulationResult`, and `SimulationConfig`.
    - `BoundedSimulator`: Executes counterfactual simulation runs within strict step, token, and time bounds.
    - Insight extraction creating candidate `HYPOTHESIS` items isolated from factual stores.
  - [ ] Export dream generation and simulation components in `src/nova/dreams/__init__.py`.
- [ ] **Story 9.2: Memory Isolation Guardrails & Storage Protection**
  - [ ] Implement `src/nova/memory/isolation.py` featuring:
    - Pydantic schemas and database constraints for simulation isolation (`SimulationRecord`, `IsolationGuardrail`).
    - `SimulationIsolationValidator`: Enforces storage-level blocks preventing records with `is_simulation = True` from being marked as `VERIFIED` or committed as factual memories.
    - Retrieval filtering utilities ensuring default queries exclude simulation records unless explicitly requested (`include_simulations = True`).
  - [ ] Update SQLite store and retrieval mechanisms (`src/nova/memory/sqlite_store.py`, `src/nova/memory/retrieval.py`, `src/nova/memory/models.py`) to integrate simulation isolation constraints.
  - [ ] Export isolation utilities in `src/nova/memory/__init__.py`.
- [ ] **Technical Documentation & Dev Review**
  - [ ] Draft `docs/api/api_contracts_sprint_09.md` and `docs/architecture/dream_engine_and_simulation_isolation.md`.
  - [ ] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards`.

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [ ] Audit dream scenario generator against prompt injection, hallucination contamination, and unbounded recursion.
- [ ] Verify simulation sandbox isolation: ensure counterfactuals/hallucinated scenarios cannot bypass boundaries to contaminate persistent memory or identity.
- [ ] Verify hardware safety & resource boundaries (GPU/VRAM guardrails, token ceiling `max_tokens = 3000`, execution timeout limits).
- [ ] Document audit report in `docs/security/security_audit_sprint_09.md` and sign off: **APPROVED**.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [ ] Implement comprehensive unit and integration tests in `tests/unit/test_dream_isolation.py`, `tests/unit/test_dream_generator.py`, and `tests/unit/test_bounded_simulator.py`.
- [ ] Validate 100% simulation metadata tagging, bounded generation budgets, storage-layer write rejection for `VERIFIED` simulation records, and retrieval exclusion by default.
- [ ] Run full project test suite and verify 100% green pass rate without regressions.
- [ ] Conduct formal **Test Automation Quality Gate Review** and submit report: `docs/testing/qa_review_sprint_09.md`.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [ ] Verify all User Stories (9.1 & 9.2) against Definition of Done:
  - Dream generation is bounded (`max_tokens = 3000`).
  - 100% dream records carry simulation metadata (`is_simulation = true`, `status = SIMULATION`, `dream_id`, `parent_memory_refs`).
  - Factual retrieval excludes simulations by default.
  - Database layer prevents simulation-to-verified contamination.
  - 100% isolation tests pass.
- [ ] Authorize sprint release and hand off to DevOps Engineer: `docs/product/po_acceptance_review_sprint_09.md`.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [ ] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_09.md`.
- [ ] Verify clean git state with atomic conventional commit messages.
- [ ] Push `feature/sprint-09-dream-generator-simulation-isolation` branch to remote origin.
- [ ] Submit GitHub Pull Request summary for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 09 kicked off on isolated branch `feature/sprint-09-dream-generator-simulation-isolation`. Please draft the Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_09.md` covering bounded dream scenario generation, simulation metadata contracts, database-level isolation guardrails, and factual retrieval filtering. | In Progress |

---

## Definition of Done (DoD) Checklist
- [ ] Dream generation is bounded (`max_tokens = 3000`, step & time limits).
- [ ] 100% dream records carry mandatory simulation metadata (`is_simulation = true`, `status = SIMULATION`, `dream_id`, `parent_memory_refs`).
- [ ] Factual retrieval excludes dreams/simulations by default (`include_simulations = false`).
- [ ] Database tests and storage guardrails prevent simulation-to-verified contamination.
- [ ] 100% isolation and simulation unit/integration tests pass.
- [ ] Quadruple-review sign-offs complete (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [ ] Feature branch pushed to GitHub with PR artifact drafted.
