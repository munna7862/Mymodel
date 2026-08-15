# Sprint 11: Sequential Cognitive Roles

## Sprint Metadata
- **Phase:** Phase 6 (Multi-Agent Cognitive Roles)
- **Sprint:** Sprint 11
- **Goal:** Implement Researcher, Critic, Simulator, and Verifier as sequential role-conditioned executions of one local model.
- **Active Branch:** `feature/sprint-11-sequential-cognitive-roles`
- **Current Persona:** SDET Architect (Handoff to Dev Architect / Senior SDE)

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-11-sequential-cognitive-roles`
- [x] Initialize central sprint tracker `task.md` with granular sub-tasks, circuit breakers, and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Pre-Development Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [x] Draft `docs/testing/test_cases_catalog_sprint_11.md` covering:
  - **Sequential Role Execution Pipeline:** Researcher $\rightarrow$ Critic $\rightarrow$ Simulator $\rightarrow$ Verifier execution order with single-model conditioning.
  - **Role Contracts & Behavioral Isolation:**
    - **Researcher:** Evidence identification, citation extraction, open questions formulation, abstract evidence provider integration without mandatory external web search.
    - **Critic:** Assumption attacking, counterexample discovery, vulnerability scoring, bias detection.
    - **Simulator:** Bounded counterfactual consequence exploration, branching scenarios, state perturbation testing.
    - **Verifier:** Evidence synthesis, contradiction resolution, assignment of strict `VerificationState`.
  - **Structured Compact Handoff Objects:** Verifying that roles exchange compact `CognitiveHandoff` payload (`claim`, `evidence_refs`, `critic_notes`, `alternatives`, `simulation_results`, `confidence`) without leaking unbounded raw prompt/response transcripts.
  - **Anti-Consensus Firewall / Unsupported Fact Filter:** Guaranteeing that unsupported consensus between roles cannot be marked as `VERIFIED` without verifiable ground-truth evidence.
  - **Hardware Resource & VRAM Control:** Measuring single-model sequential resource envelope, enforcing sequential execution lock, context window bounds, and GPU telemetry recording.
- [x] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [ ] **Story 11.1: Role Contracts & Abstract Evidence Provider**
  - [ ] Implement `src/nova/agents/researcher.py`: Researcher role with abstract `EvidenceProvider` protocol, retrieval filtering, and question decomposition.
  - [ ] Implement `src/nova/agents/critic.py`: Critic role with dialectical challenge formulation, counterexample synthesis, and assumption stress-testing.
  - [ ] Implement `src/nova/agents/simulator.py`: Simulator role with bounded counterfactual exploration, hypothetical branching, and consequence projection.
  - [ ] Implement `src/nova/agents/verifier.py`: Verifier role with multi-perspective synthesis, evidence corroboration gate, and `VerificationState` assignment.
- [ ] **Story 11.2: Structured Compact Handoffs & Schemas**
  - [ ] Implement `src/nova/agents/schemas.py`: Pydantic models for `CognitiveHandoff`, `ResearchOutput`, `CriticOutput`, `SimulationOutput`, `VerificationOutput`, and `RoleConfig`.
  - [ ] Implement strict context compaction preventing raw transcript bloating between role transitions.
- [ ] **Story 11.3: Sequential Coordinator & Resource Controller**
  - [ ] Implement `src/nova/agents/coordinator.py`: Sequential pipeline orchestrator ensuring single-model lock, sequential transition enforcement, VRAM envelope monitoring, and GPU telemetry capture.
  - [ ] Update and export role components in `src/nova/agents/__init__.py`.
- [ ] **Technical Documentation & Dev Review**
  - [ ] Draft `docs/api/api_contracts_sprint_11.md` and `docs/architecture/sequential_cognitive_roles.md`.
  - [ ] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards`.

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [ ] Audit role prompting and transitions against prompt injection, jailbreak transfer across role boundaries, and hallucination propagation.
- [ ] Verify that uncorroborated consensus cannot bypass verification boundaries to contaminate long-term memory.
- [ ] Verify execution sandboxing, token consumption limits, and single-model sequential concurrency locks.
- [ ] Document audit report in `docs/security/security_audit_sprint_11.md` and issue security sign-off: **APPROVED**.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [ ] Implement comprehensive unit and integration tests in `tests/unit/test_multi_agent_roles.py`.
- [ ] Validate sequential execution flow, structured handoff schemas, anti-consensus guardrails, context compaction bounds, and GPU telemetry capture.
- [ ] Run full project test suite and verify 100% green pass rate without regressions.
- [ ] Conduct formal **Test Automation Quality Gate Review** and submit report: `docs/testing/qa_review_sprint_11.md`.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [ ] Verify all User Stories (11.1, 11.2, 11.3) against Definition of Done:
  - Four roles execute sequentially.
  - Structured handoffs work cleanly.
  - Unsupported consensus cannot become VERIFIED.
  - Context growth is strictly bounded.
  - GPU telemetry is recorded.
  - 100% green test suite.
- [ ] Authorize sprint release and hand off to DevOps Engineer: `docs/product/po_acceptance_review_sprint_11.md`.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [ ] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_11.md`.
- [ ] Verify clean git state with atomic conventional commit messages.
- [ ] Push `feature/sprint-11-sequential-cognitive-roles` branch to remote origin.
- [ ] Submit GitHub Pull Request summary for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 11 kicked off on isolated branch `feature/sprint-11-sequential-cognitive-roles`. Please draft the Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_11.md`. | Completed / Resolved |
| 2 | SDET Architect | Dev Architect / Senior SDE | Pre-Development Test Cases Catalog committed (`docs/testing/test_cases_catalog_sprint_11.md`). Proceed with Phase 3 production implementation (`schemas.py`, `researcher.py`, `critic.py`, `simulator.py`, `verifier.py`, `coordinator.py`). | Pending / In Progress |

---

## Definition of Done (DoD) Checklist
- [ ] Four roles (Researcher, Critic, Simulator, Verifier) execute sequentially.
- [ ] Structured handoffs work cleanly with compact payload models.
- [ ] Unsupported consensus cannot become VERIFIED.
- [ ] Context growth is bounded.
- [ ] GPU telemetry is recorded.
- [ ] 100% test pass rate across the full project test suite.
- [ ] Quadruple-review sign-offs complete (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [ ] Feature branch pushed to GitHub with PR artifact drafted.
