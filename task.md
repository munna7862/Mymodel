# Sprint 01: ModelProvider Abstraction Layer

## Sprint Metadata
- **Phase:** Phase 1 (Agent Core & Identity API)
- **Sprint:** Sprint 01
- **Goal:** Create a vendor-agnostic, decoupled model generation interface with asynchronous Ollama support (`nchapman/dolphin3.0-qwen2.5:3b`), robust error/retry handling, cancellation support, and a fast, deterministic MockProvider for hermetic unit testing.
- **Active Branch:** `feature/sprint-01-model-provider-abstraction`
- **Current Persona:** SDET Architect $\rightarrow$ Handoff to Dev Architect & Senior SDE

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-01-model-provider-abstraction`
- [x] Initialize central sprint tracker `task.md` with granular sub-tasks and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [x] Draft `docs/testing/test_cases_catalog_sprint_01.md` covering:
  - Positive / Happy Paths: `ModelProvider` contract compliance, `OllamaProvider.generate()`, `OllamaProvider.stream()`, `MockProvider` deterministic response generation, model health and metadata introspection (`health()`, `model_info()`).
  - Negative / Error Paths: Connection timeouts, HTTP 5xx error handling with exponential backoff & jitter, connection refused (daemon offline), unparseable JSON/NDJSON streams, invalid request payloads.
  - Boundary / Edge Cases: Async request cancellation (`asyncio.CancelledError`), empty streaming chunks, token timing metadata calculation (TTFT, tokens/sec, prompt vs completion token counts), strict decoupling (zero embedding methods on `ModelProvider`).
- [x] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [ ] **Story 1.1: Generation Provider Contract & Schemas**
  - [ ] Implement `src/nova/model/provider.py` with abstract base class `ModelProvider` (`generate`, `stream`, `health`, `model_info`).
  - [ ] Create strict Pydantic schemas in `src/nova/model/schemas.py` (`GenerationRequest`, `GenerationResult`, `TokenUsage`, `TimingMetrics`, `ModelInfo`, `HealthStatus`).
  - [ ] Ensure absolute decoupling from embedding APIs (no `embed()` on `ModelProvider`).
- [ ] **Story 1.2: OllamaProvider Implementation**
  - [ ] Implement `src/nova/model/ollama.py` using `httpx.AsyncClient`.
  - [ ] Implement timeout, retry logic with exponential backoff and jitter for transient errors.
  - [ ] Parse streaming NDJSON response deltas with token timing and metadata calculation.
  - [ ] Implement async cancellation and graceful client session resource cleanup.
- [ ] **Story 1.3: MockProvider Implementation**
  - [ ] Implement `src/nova/model/mock.py` for deterministic testing without live Ollama or GPU dependencies.
  - [ ] Support configurable responses, streaming token simulation, latency delays, and synthetic error injection.
- [ ] **Technical Documentation & Dev Review**
  - [ ] Draft `docs/api/api_contracts_sprint_01.md` with typed method signatures, input/output schemas, and error contracts.
  - [ ] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards` (strict typing, centralized error handling, resource cleanup).

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [ ] Audit `OllamaProvider` network interaction, input validation, and timeout bounds against DoS / resource exhaustion (`docs/security/security_audit_sprint_01.md`).
- [ ] Validate prompt sanitization, secret hygiene (no hardcoded credentials), and local host binding security.
- [ ] Sign off on Security Audit Gate.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [ ] Implement hermetic unit test suite in `tests/unit/test_model_provider.py` validating `ModelProvider` contract, `MockProvider` streaming/errors, schemas, and timeout/cancellation mechanics.
- [ ] Implement live integration test suite in `tests/integration/test_ollama_provider.py` for hardware/Ollama validation (`@pytest.mark.integration`).
- [ ] Execute test suite with `pytest` and verify 100% green pass rate across unit and integration tests.
- [ ] Conduct formal **Test Automation Quality Gate Review** and submit report to Product Owner.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [ ] Verify all User Stories (1.1, 1.2, 1.3) against Definition of Done:
  - Vendor-agnostic contract verified.
  - Embeddings strictly decoupled.
  - Ollama and Mock providers pass contract tests.
  - Cancellation, timeout, and retry paths verified.
  - 100% pytest pass rate.
- [ ] Authorize sprint release and hand off to DevOps Engineer.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [ ] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_01.md`.
- [ ] Verify clean git state with atomic conventional commit messages.
- [ ] Push `feature/sprint-01-model-provider-abstraction` branch to remote origin.
- [ ] Submit GitHub Pull Request summary for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 01 kicked off on `feature/sprint-01-model-provider-abstraction`. Please draft the Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_01.md`. | Completed / Resolved |
| 2 | SDET Architect | Dev Architect / Senior SDE | Pre-Development Test Cases Catalog committed (`docs/testing/test_cases_catalog_sprint_01.md`). Proceed with Phase 3 production implementation (`src/nova/model/`). | Active / In Progress |

---

## Definition of Done (DoD) Checklist
- [ ] Provider contract is model/vendor agnostic with strict Pydantic schemas.
- [ ] Embedding is strictly decoupled from generation.
- [ ] `OllamaProvider` and `MockProvider` pass contract verification.
- [ ] Cancellation, timeout, and retry paths with exponential backoff are fully tested.
- [ ] 100% pytest pass rate.
- [ ] Quadruple-review sign-offs complete (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [ ] Feature branch pushed to GitHub with PR artifact drafted.
