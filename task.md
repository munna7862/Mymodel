# Sprint 14: Hardware Telemetry, Idle Detector & Resource Governor

## Sprint Metadata
- **Phase:** Phase 9 (Autonomous Idle Training)
- **Sprint:** Sprint 14
- **Goal:** Implement deterministic idle/resource state evaluation before any background job starts, enforcing user-activity primacy, AC power, battery, thermal, and RAM guardrails with hysteresis.
- **Active Branch:** `feature/sprint-14-resource-governor`
- **Pull Request:** [#15 (feat(scheduler): Sprint 14 - Hardware Telemetry, Idle Detector & Resource Governor)](https://github.com/munna7862/Mymodel/pull/15)
- **Status:** COMPLETED & SIGNED OFF

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-14-resource-governor`
- [x] Initialize central sprint tracker `task.md` with granular sub-tasks, telemetry policies, and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Pre-Development Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [x] Draft `docs/testing/test_cases_catalog_sprint_14.md` covering:
  - **User Inactivity Detection & State Machine:**
    - Windows `GetLastInputInfo` ctypes probe and cross-platform mock fallbacks.
    - Deterministic state machine transitions (`ACTIVE`, `IDLE_PENDING`, `IDLE_CONFIRMED`).
    - Configurable idle threshold (default 20 min / 1200 sec) with sub-second clock skew protection.
    - Immediate user-active preemption on keyboard/mouse input reset.
  - **Hardware Telemetry & Resource Policy Evaluation:**
    - AC power requirement validation (`require_ac: true`).
    - Battery percentage floor evaluation (minimum 50%).
    - GPU temperature soft-limit evaluation (maximum 78°C).
    - Free system RAM minimum evaluation (minimum 4 GB / 4096 MB).
    - Dynamic NVML / `pynvml` / `nvidia-smi` GPU thermal probing with safe fallback.
  - **Hysteresis & Anti-Oscillation Guardrails:**
    - Distinct pause vs. resume thresholds for GPU temperature, battery, and free RAM.
    - Oscillatory input simulation ensuring jobs are not repeatedly started and stopped within flapping windows.
  - **Structured Resource Decision State Machine:**
    - Deterministic structured evaluation returning states: `ACTIVE`, `IDLE_PENDING`, `READY`, `BLOCKED`.
    - Observable, human-readable blocked condition reasons list.
    - Strict user-interaction outranking preventing any background execution during active user sessions.
- [x] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [x] **Story 14.1: User Inactivity Detector & State Machine**
  - [x] Implement `src/nova/scheduler/idle_detector.py`:
    - `IdleDetector` class wrapping Windows OS input telemetry with ctypes `LASTINPUTINFO`.
    - Cross-platform abstracted probe interface with dependency injection for testability.
    - Deterministic idle state machine (`UserActivityState`: `ACTIVE`, `IDLE_PENDING`, `IDLE_CONFIRMED`).
    - Configurable duration thresholds with reset and polling methods.
- [x] **Story 14.2: Resource Governor & Telemetry Policy Engine**
  - [x] Implement `src/nova/scheduler/resource_manager.py`:
    - `ResourcePolicyConfig` schema with YAML loader (`config/scheduler.yaml`).
    - Multi-metric hardware telemetry collector (psutil for battery/RAM/power, pynvml/subprocess for GPU thermal).
    - Hysteresis evaluation engine maintaining separate start/resume vs. pause thresholds.
- [x] **Story 14.3: Structured Priority State & Decision Engine**
  - [x] Implement `ResourceGovernor` orchestration class:
    - Structured decision dataclass / Pydantic schema: `ResourceDecision` (`state`: `ACTIVE` | `IDLE_PENDING` | `READY` | `BLOCKED`, `is_eligible`: bool, `reasons`: list[str], `metrics`: dict).
    - User primacy guard: user activity immediately transitions governor to `ACTIVE` / `BLOCKED`.
    - Scheduler package exports in `src/nova/scheduler/__init__.py`.
  - [x] Create `config/scheduler.yaml` with production-grade defaults and hysteresis bounds.
- [x] **Technical Documentation & Dev Review**
  - [x] Draft `docs/api/api_contracts_sprint_14.md` and `docs/architecture/resource_governor_and_idle_detection.md`.
  - [x] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards`.

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [x] Audit ctypes Windows API calls and system telemetry hooks for buffer overflows, memory leaks, and privileges.
- [x] Verify non-blocking telemetry calls to ensure zero UI freezes or thread starvation.
- [x] Ensure safe fallback when NVML or battery metrics are unavailable (fail-safe defaults).
- [x] Document audit report in `docs/security/security_audit_sprint_14.md` and issue security sign-off.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [x] Implement unit tests in `tests/unit/test_idle_governor.py`.
- [x] Implement integration tests in `tests/integration/test_scheduler_governor_pipeline.py`.
- [x] Verify 100% test pass rate across unit and integration suites without regressions.
- [x] Conduct formal **Test Automation Quality Gate Review** and submit report: `docs/testing/qa_review_sprint_14.md`.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [x] Verify all User Stories (14.1, 14.2, 14.3) against Definition of Done:
  - Inactivity detection and state machine deterministic transitions verified.
  - Resource policy defaults (AC required, 50% battery, 78°C GPU temp, 4GB RAM) tested.
  - Hysteresis thresholds tested and verified against flapping.
  - Block reasons observable and human-readable.
  - User-active state unconditionally outranks background tasks.
  - 100% test pass rate.
- [x] Authorize sprint release and hand off to DevOps Engineer: `docs/product/po_acceptance_review_sprint_14.md`.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [x] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_14.md`.
- [x] Verify clean git state with atomic conventional commit messages.
- [x] Push `feature/sprint-14-resource-governor` branch to remote origin.
- [x] Submit GitHub Pull Request summary for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 14 kicked off on branch `feature/sprint-14-resource-governor`. Central tracker initialized. Please draft Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_14.md`. | RESOLVED — Test Cases Catalog committed. |
| 2 | SDET Architect | Dev Architect | Test Cases Catalog verified and committed. Ready for production implementation of Idle Detector, Resource Policy, Hysteresis, and Resource Governor. | RESOLVED — Handed off to Dev Architect. |
| 3 | Dev Architect | Security Officer | Production implementation completed (`idle_detector.py`, `resource_manager.py`, `config/scheduler.yaml`, API contracts, and architecture design). Dev Technical Code Acceptance Review PASSED. Handing off for Security & AI Safety Audit. | RESOLVED — Ready for Security Audit. |
| 4 | Security Officer | SDET Architect | Security and safety audit completed with zero vulnerabilities. Memory integrity, non-blocking telemetry, and shell execution safety verified. Ready for QA test automation and Quality Gate. | RESOLVED — Handed off to SDET Architect. |
| 5 | SDET Architect | Product Owner | 100% green execution report delivered (310/310 passed, 24 Sprint 14 tests green). Handing over for PO Acceptance Review. | RESOLVED — Ready for PO Review. |
| 6 | Product Owner | DevOps Engineer | Sprint 14 features approved and release authorized. Cleared for PR packaging, atomic commit, and remote git push. | RESOLVED — PR artifact created, branch committed and pushed. |

---

## Definition of Done (DoD) Checklist
- [x] Idle transitions are deterministic across all state boundaries.
- [x] AC power, battery floor (50%), GPU thermal soft-limit (78°C), and free RAM (4 GB) policies tested.
- [x] Hysteresis anti-flapping guardrails tested with distinct resume/pause thresholds.
- [x] Block reasons are observable, structured, and human-readable.
- [x] User-active state strictly outranks and halts/prevents background execution.
- [x] 100% test pass rate across the full project test suite (310 passed, 7 skipped, 0 failed).
- [x] Quadruple-review sign-offs complete (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [x] Feature branch pushed to GitHub with PR artifact drafted and submitted.
