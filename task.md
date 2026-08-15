# Sprint 05: Experience Extraction, Provenance & Verification State

## Sprint Metadata
- **Phase:** Phase 3 (Learning & Verification)
- **Sprint:** Sprint 05
- **Goal:** Convert interactions into structured claims without treating model confidence as truth, enforcing mandatory provenance, separated numeric confidence vs. verification states, and strict verification policies.
- **Active Branch:** `feature/sprint-05-experience-extraction-verification`
- **Current Persona:** DevOps Engineer $\rightarrow$ Closed / Merged to Remote

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-05-experience-extraction-verification`
- [x] Initialize central sprint tracker `task.md` with granular sub-tasks and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [x] Draft `docs/testing/test_cases_catalog_sprint_05.md` covering:
  - **Atomic Claim Extraction:** Subject-Predicate-Object triple extraction, confidence bounds, mandatory provenance capture, conversation vs. durable knowledge filtering.
  - **Knowledge State Classification:** Explicit classification of states (`OBSERVED`, `VERIFIED`, `PROBABLE`, `HYPOTHESIS`, `SIMULATION`, `UNKNOWN`, `CONTRADICTED`, `SUPERSEDED`), decoupled from raw numeric confidence.
  - **Provenance & Evidence Schemas:** Strict Pydantic models for `SourceType`, `ProvenanceRecord`, `EvidenceReference`, and `Claim`.
  - **Verification Policy Engine:** Anti-self-verification guardrails (model output cannot verify itself regardless of confidence), verification source hierarchy (`USER_CORRECTION`, `INTERNAL_MEMORY`, `LOCAL_TOOL`, `EXTERNAL_SOURCE`, `MULTI_AGENT_CONSENSUS`), simulation isolation (simulation cannot directly transition to `VERIFIED`), fallback to uncertain/hypothesis state for unsupported claims.
- [x] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [x] **Story 5.1: Atomic Experience Extraction & Provenance Schemas**
  - [x] Implement `src/nova/learning/schemas.py` containing Pydantic schemas for `VerificationState`, `SourceType`, `EvidenceReference`, `ProvenanceRecord`, and `AtomicClaim`.
  - [x] Implement `src/nova/learning/extractor.py` with `ExperienceExtractor` to parse interactions into structured claims with mandatory provenance linkage.
  - [x] Enforce durable knowledge conversion criteria (preventing arbitrary conversational chatter from polluting permanent knowledge).
- [x] **Story 5.2: Knowledge State Classifier & Confidence Separation**
  - [x] Implement state evaluation logic in `src/nova/learning/state.py` or `extractor.py` ensuring separation between numeric score $[0.0, 1.0]$ and `VerificationState`.
  - [x] Ensure state transitions respect immutable history and evidence thresholds.
- [x] **Story 5.3: Verification Policy Engine**
  - [x] Implement `src/nova/learning/verifier.py` with `VerificationPolicyEngine` enforcing strict verification rules:
    - Rule 1: Model self-generated assertions cannot verify themselves purely on high confidence score.
    - Rule 2: Grounded source verification requires verifiable proof (`USER_CORRECTION`, `LOCAL_TOOL`, `EXTERNAL_SOURCE`, `INTERNAL_MEMORY`, `MULTI_AGENT_CONSENSUS`).
    - Rule 3: Unsupported or model-only claims default to `HYPOTHESIS` or `PROBABLE` (never `VERIFIED`).
    - Rule 4: `SIMULATION` claims remain strictly quarantined in `SIMULATION` state and cannot transition to `VERIFIED` directly.
  - [x] Implement `src/nova/learning/__init__.py` with public exports.
- [x] **Technical Documentation & Dev Review**
  - [x] Draft `docs/api/api_contracts_sprint_05.md` and `docs/architecture/experience_extraction_and_verification.md`.
  - [x] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards`.

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [x] Audit anti-hallucination and self-verification defenses (ensuring model hallucinations cannot self-elevate to verified knowledge).
- [x] Audit simulation memory isolation (preventing synthetic simulation artifacts from breaching factual knowledge stores).
- [x] Audit input sanitization and schema boundary validations for external/tool provenance metadata.
- [x] Document audit report in `docs/security/security_audit_sprint_05.md` and sign off: **APPROVED**.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [x] Implement unit and integration tests in `tests/unit/test_experience_extraction.py`.
- [x] Test extraction of atomic subject-predicate-object claims with complete provenance metadata.
- [x] Test state machine classifications and separation from floating point confidence scores.
- [x] Test verification policies (self-verification rejection, tool/user verification upgrades, simulation quarantine, unknown/hypothesis fallbacks).
- [x] Run pytest suite and verify 100% green pass rate without regressions across existing test suites (137 passed).
- [x] Conduct formal **Test Automation Quality Gate Review** and submit report: **APPROVED**.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [x] Verify all User Stories (5.1, 5.2, 5.3) against Definition of Done:
  - Atomic claims extracted with subject, predicate, object, provenance, source type, confidence, and evidence.
  - Confidence and verification state are explicitly separate.
  - Provenance is mandatory on all extracted claims.
  - Unsupported claims remain uncertain (`HYPOTHESIS`/`UNKNOWN`/`PROBABLE`).
  - Simulation cannot become `VERIFIED` directly.
  - 100% test pass rate.
- [x] Authorize sprint release and hand off to DevOps Engineer: **APPROVED**.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [x] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_05.md`.
- [x] Verify clean git state with atomic conventional commit messages.
- [x] Push `feature/sprint-05-experience-extraction-verification` branch to remote origin.
- [x] Submit GitHub Pull Request summary for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 05 kicked off on isolated branch `feature/sprint-05-experience-extraction-verification`. Please draft the Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_05.md`. | Completed / Resolved |
| 2 | SDET Architect | Dev Architect / Senior SDE | Pre-Development Test Cases Catalog committed (`docs/testing/test_cases_catalog_sprint_05.md`). Proceed with Phase 3 production implementation (`schemas.py`, `extractor.py`, `state.py`, `verifier.py`). | Completed / Resolved |
| 3 | Dev Architect | Security Officer | Phase 3 implementation complete with Pydantic domain models, state machine transitions, anti-self-verification policy engine, and noise filter. Handing off for Security & AI Safety Audit. | Completed / Resolved |
| 4 | Security Officer | SDET Architect | Security audit passed with zero vulnerabilities (`docs/security/security_audit_sprint_05.md`). Anti-self-verification, simulation quarantine, and schema bounds verified. Cleared for Phase 5 test automation. | Completed / Resolved |
| 5 | SDET Architect | Product Owner | Automated test suite passes 100% green (137 passed, 0 failed in 15.33s). Quality gate report committed (`docs/testing/qa_review_sprint_05.md`). Handing off for Product Owner Acceptance Review. | Completed / Resolved |
| 6 | Product Owner | DevOps Engineer | All User Stories 5.1, 5.2 & 5.3 and Definition of Done criteria verified and signed off (`docs/product/po_acceptance_review_sprint_05.md`). Cleared for PR packaging and remote push. | Completed / Resolved |
| 7 | DevOps Engineer | Human PO | Feature branch committed, pushed to origin, PR description generated in `docs/pull_requests/pull_request_sprint_05.md`. Sprint 05 closed. | Completed / Resolved |

---

## Definition of Done (DoD) Checklist
- [x] Atomic claims extracted with structured SPO representation.
- [x] Confidence and verification state are strictly decoupled.
- [x] Provenance is mandatory on every extracted claim.
- [x] Unsupported claims remain uncertain (`HYPOTHESIS` / `PROBABLE` / `UNKNOWN`).
- [x] Simulation claims cannot become `VERIFIED` directly.
- [x] 100% test pass rate across all suites (137 passed).
- [x] Quadruple-review sign-offs complete (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [x] Feature branch pushed to GitHub with PR artifact drafted.
