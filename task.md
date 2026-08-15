# Sprint 08: Metacognition, Self-Criticism & Refinement

## Sprint Metadata
- **Phase:** Phase 4 (Autonomous Thought Engine)
- **Sprint:** Sprint 08
- **Goal:** Audit thought candidates for unsupported assumptions, circular reasoning, weak evidence, and simulation leakage. Provide a structured refinement pipeline (DRAFT → CRITIC → ALTERNATIVES → EVIDENCE CHECK → FINAL) that generates validated conclusions with evidence references while isolating internal chain-of-thought and enforcing Phase 4 resource budgets.
- **Active Branch:** `feature/sprint-08-metacognition-self-criticism-refinement`
- **Current Persona:** Scrum Master → SDET Architect (Handoff)

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-08-metacognition-self-criticism-refinement`
- [x] Initialize central sprint tracker `task.md` with granular sub-tasks, circuit breakers, and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Pre-Development Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [x] Draft `docs/testing/test_cases_catalog_sprint_08.md` covering:
  - **Unsupported Assumptions Detection:** Heuristic & semantic detection of unwarranted premise claims lacking ground evidence.
  - **Evidence Strength Evaluation:** Scoring evidence quality, relevance, source reliability, and penalizing missing/unverified sources.
  - **Counterarguments & Contradictions:** Evaluating counter-claims and identifying direct logical contradictions between premise and conclusion.
  - **Circularity Detection:** Detecting circular definitions/reasoning fixtures (conclusion assumed in premise) and lowering confidence / rejecting candidate.
  - **Simulation Boundaries & Leakage:** Flagging ungrounded simulation assertions; requiring explicit simulation context tags; preventing hypothetical state leakage into factual conclusions.
  - **No Invented Verification Rule:** The critic can reduce confidence or reject conclusions, but must NEVER fabricate verification or synthesize fake evidence.
  - **Structured Refinement Pipeline:** Executing `DRAFT → CRITIC → ALTERNATIVES → EVIDENCE CHECK → FINAL` step-by-step with state transitions.
  - **Chain-of-Thought Isolation:** Ensuring final persisted records contain only synthesized conclusions, confidence scores, and evidence references, strictly isolating internal scratchpad/criticism tokens.
  - **Phase 4 Resource Budgets:** Enforcing token limits, iteration bounds, and execution timeouts.
- [x] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [x] **Story 8.1: Self-Critic Auditor**
  - [x] Implement `src/nova/metacognition/self_critic.py` featuring:
    - Pydantic models for `CritiqueCategory`, `CritiqueIssue`, `CritiqueVerdict`, `EvidenceAssessment`, `CritiqueReport`, and `SelfCriticConfig`.
    - `SelfCritic`: Comprehensive auditor evaluating:
      - Unsupported assumptions;
      - Evidence strength and grounding score;
      - Counterargument identification;
      - Logical contradiction detection;
      - Circular reasoning pattern detection;
      - Simulation boundary validation (preventing simulation leakage into factual assertions without explicit simulation context).
    - Strict confidence penalty / candidate rejection logic that refuses to invent verification.
  - [x] Export `SelfCritic` and related models in `src/nova/metacognition/__init__.py`.
- [x] **Story 8.2: Structured Refinement Pipeline**
  - [x] Implement `src/nova/metacognition/refinement.py` featuring:
    - Pydantic models for `RefinementStage`, `RefinementStatus`, `RefinementStepRecord`, `RefinementConfig`, and `RefinedConclusionRecord`.
    - `RefinementPipeline`: Deterministic pipeline implementing `DRAFT → CRITIC → ALTERNATIVES → EVIDENCE CHECK → FINAL`.
    - Sanitization method `to_durable_record()` ensuring raw critic scratchpad / intermediate CoT tokens are not leaked into persistent knowledge stores.
    - Budget enforcement: max iteration ceiling, token budget monitoring, timeout circuit breakers.
  - [x] Export `RefinementPipeline` in `src/nova/metacognition/__init__.py`.
- [x] **Technical Documentation & Dev Review**
  - [x] Draft `docs/api/api_contracts_sprint_08.md` and `docs/architecture/metacognition_self_criticism.md`.
  - [x] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards`.

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [x] Audit self-critic and refinement pipeline against adversarial inputs, prompt injection via thought candidates, and hallucination loops.
- [x] Verify simulation leakage defense: ensure hypothetical/simulated facts cannot bypass boundary checks to become durable beliefs.
- [x] Verify raw reasoning and critique isolation (privacy and anti-leakage compliance).
- [x] Verify computational resource bounds (preventing infinite refinement loops / recursion DoS).
- [x] Document audit report in `docs/security/security_audit_sprint_08.md` and sign off: **APPROVED**.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [x] Implement comprehensive unit and integration tests in `tests/unit/test_self_critic.py` and `tests/unit/test_refinement.py`.
- [x] Validate assumption detection, circularity rejection, simulation leakage detection, evidence grading, and the full `DRAFT → CRITIC → ALTERNATIVES → EVIDENCE CHECK → FINAL` lifecycle.
- [x] Run full project test suite and verify 100% green pass rate without regressions (195 passed).
- [x] Conduct formal **Test Automation Quality Gate Review** and submit report: `docs/testing/qa_review_sprint_08.md`.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [x] Verify all User Stories (8.1 & 8.2) against Definition of Done:
  - Unsupported assumptions are flagged and confidence adjusted.
  - Circular reasoning fixtures are rejected or downgraded.
  - Simulation references require explicit simulation context.
  - Refinement pipeline transitions follow `DRAFT → CRITIC → ALTERNATIVES → EVIDENCE CHECK → FINAL`.
  - Final records contain conclusions and evidence references, isolating hidden CoT.
  - Phase 4 budgets are strictly respected.
  - 100% test pass rate (195 passed).
- [x] Authorize sprint release and hand off to DevOps Engineer: `docs/product/po_acceptance_review_sprint_08.md`.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [x] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_08.md`.
- [x] Verify clean git state with atomic conventional commit messages.
- [x] Push `feature/sprint-08-metacognition-self-criticism-refinement` branch to remote origin.
- [x] Submit GitHub Pull Request summary for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 08 kicked off on isolated branch `feature/sprint-08-metacognition-self-criticism-refinement`. Please draft the Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_08.md`. | Completed / Resolved |
| 2 | SDET Architect | Dev Architect / Senior SDE | Pre-Development Test Cases Catalog committed (`docs/testing/test_cases_catalog_sprint_08.md`). Proceed with Phase 3 production implementation (`self_critic.py`, `refinement.py`, docs, exports). | Completed / Resolved |
| 3 | Dev Architect | Security Officer | Phase 3 implementation complete with SelfCritic, RefinementPipeline, domain models, and architecture docs. Handing off for Security & AI Safety Audit. | Completed / Resolved |
| 4 | Security Officer | SDET Architect | Security & AI Safety audit passed with zero vulnerabilities (`docs/security/security_audit_sprint_08.md`). Simulation leakage protection, CoT isolation, and budget guards verified. Cleared for Phase 5 test automation. | Completed / Resolved |
| 5 | SDET Architect | Product Owner | Automated test suite passes 100% green (195 passed, 0 failed in 13.56s). Quality gate report committed (`docs/testing/qa_review_sprint_08.md`). Handing off for Product Owner Acceptance Review. | Completed / Resolved |
| 6 | Product Owner | DevOps Engineer | All User Stories 8.1 & 8.2 and Definition of Done criteria verified and signed off (`docs/product/po_acceptance_review_sprint_08.md`). Cleared for PR packaging and remote push. | Completed / Resolved |
| 7 | DevOps Engineer | Human PO | Feature branch pushed to GitHub and PR #9 submitted: https://github.com/munna7862/Mymodel/pull/9 (`docs/pull_requests/pull_request_sprint_08.md`). Sprint 08 closed. | Completed / Resolved |

---

## Definition of Done (DoD) Checklist
- [x] Unsupported assumptions are detected.
- [x] Circular reasoning fixtures are rejected/lowered.
- [x] Simulation references require explicit simulation context (simulation leakage prevention).
- [x] Critic never invents verification; rejects or reduces confidence appropriately.
- [x] Refinement pipeline executes `DRAFT → CRITIC → ALTERNATIVES → EVIDENCE CHECK → FINAL`.
- [x] Final records contain conclusions and evidence references, isolating hidden chain-of-thought.
- [x] Refinement respects Phase 4 budgets (token limits, max iterations, timeouts).
- [x] 100% test pass rate across all project test suites (195 passed).
- [x] Quadruple-review sign-offs complete (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [x] Feature branch pushed to GitHub with PR artifact drafted.
