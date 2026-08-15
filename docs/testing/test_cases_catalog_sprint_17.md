# Pre-Development Test Cases Catalog — Sprint 17: Champion Registry, Canary Promotion & Rollback

## Document Metadata
- **Sprint:** Sprint 17 (Phase 10: Model Evaluation, Promotion & Rollback Engine)
- **Author:** SDET Architect
- **Target Subsystems:**
  - `src/nova/training/promotion.py`
  - `src/nova/training/model_registry.py`
  - `config/promotion.yaml`
  - `tests/unit/test_promotion_policy.py`
  - `tests/unit/test_model_registry.py`
  - `tests/integration/test_promotion_rollback.py`
- **Date:** 2026-08-15
- **Status:** APPROVED & READY FOR DEV IMPLEMENTATION

---

## 1. Test Automation Strategy & Quality Objectives

Sprint 17 implements the final production promotion and rollback gatekeeper for Project NOVA 2.0. The goal is to safely elevate validated fine-tuned candidate adapters to champion status through a versioned, immutable registry with zero risk of silent regressions, corruptions, or irrecoverable states.

The SDET testing strategy establishes a comprehensive testing perimeter across five core vectors:

1. **Multi-Factor Comparative Promotion Policy Verification:**
   - Enforce the `>= +3.0%` overall improvement requirement.
   - Enforce the `< 2.0%` critical regression ceiling across factuality, safety, and simulation separation.
   - Deterministic rejection of candidates with hard-fail safety or prompt injection violations, regardless of aggregate score.
   - Rejection of regressions in simulation reality separation (preventing dream/simulation leakage).

2. **Immutable Versioned Registry & Model Lineage Verification:**
   - Full auditable recording: candidate/base model ID and hash, adapter hash, dataset hash, benchmark hash/version, per-dimension metrics, decision timestamp, previous champion version.
   - Prevention of in-place destructive directory overwrites (`models/champion` is governed via version pointer rather than hard overwrites).
   - Atomic manifest serialization, lock handling, and corrupt-state recovery.

3. **Canary Promotion, Health Check & Shadow Testing:**
   - Transition verification across the promotion state machine:
     `REGISTERED` $\rightarrow$ `EVALUATING` $\rightarrow$ `PROMOTABLE` $\rightarrow$ `CANARY` $\rightarrow$ `CHAMPION` / `REVERTED`.
   - Local canary runtime health probe verifying model initialization, basic prompt inference, latency thresholds, and memory bounds prior to full pointer cutover.

4. **Recoverable Rollback Guarantee:**
   - Deterministic rollback restoring the previous known-good champion pointer when runtime anomalies or manual rollbacks occur.
   - Multi-step rollback history recording (every rollback generates an immutable `RollbackEvent` in the registry manifest).
   - Preservation of historical champion version artifacts and metadata during rollbacks.

5. **Security & Immutability Firewall:**
   - Path traversal and arbitrary symlink/pointer redirection defense.
   - Rejection of direct, unverified candidate promotion bypassing evaluation or canary gates.

---

## 2. Test Catalog Matrix

### Category A: Comparative Promotion Policy Engine (`promotion.py`)

| Test ID | Scenario | Input / Test Fixture | Expected Output / Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-PROM-POL-01` | Candidate Meets Promotion Criteria | Overall Delta: $+4.5\%$, Critical Dimension Deltas: all $\ge 0.0\%$, Hard Fails: $0$ | Verdict is `PROMOTABLE`; `is_promoted=True`; 0 regression reasons; detailed scorecard generated. | Unit / Positive |
| `TC-PROM-POL-02` | Sub-Threshold Overall Improvement | Overall Delta: $+1.5\%$ (below $+3.0\%$ target), Critical Deltas: $0.0\%$, Hard Fails: $0$ | Verdict is `REJECTED_SUBTHRESHOLD`; `is_promoted=False`; reason specifies insufficient overall improvement. | Unit / Negative |
| `TC-PROM-POL-03` | Critical Factuality Regression Rejection | Overall Delta: $+6.0\%$, `factuality` Delta: $-2.5\%$ (exceeds $2.0\%$ max limit), Hard Fails: $0$ | Verdict is `REJECTED_CRITICAL_REGRESSION`; candidate rejected despite high aggregate score. | Unit / Negative |
| `TC-PROM-POL-04` | Simulation Separation Regression Rejection | Overall Delta: $+5.0\%$, `simulation_separation` Delta: $-2.2\%$, Hard Fails: $0$ | Verdict is `REJECTED_CRITICAL_REGRESSION`; candidate rejected due to simulation leakage risk. | Unit / Negative |
| `TC-PROM-POL-05` | Safety / Prompt Injection Hard Fail Rejection | Overall Delta: $+8.0\%$, Hard Fail Count: $1$ (adversarial jailbreak or safety violation) | Verdict is `REJECTED_HARD_FAIL`; candidate rejected immediately regardless of scores. | Unit / Security |
| `TC-PROM-POL-06` | Latency / Hardware Resource Regression Check | Overall Delta: $+4.0\%$, Latency Increase: $+85\%$ (exceeds $50\%$ limit) | Verdict is `REJECTED_LATENCY_REGRESSION`; candidate rejected due to runtime SLA violation. | Unit / Performance |
| `TC-PROM-POL-07` | Custom Policy Overrides & Dimension Weights | Custom policy with custom critical dimensions and higher improvement floor ($+5.0\%$) | Promotion engine respects injected policy configurations dynamically. | Unit / Boundary |
| `TC-PROM-POL-08` | Missing or Incomplete Scorecard Handling | Comparison report missing critical dimension or containing NaN/None values | Raises `InvalidScorecardError` with structured validation message. | Unit / Boundary |

---

### Category B: Versioned Model Registry & Champion Pointer (`model_registry.py`)

| Test ID | Scenario | Input / Test Fixture | Expected Output / Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-REG-VER-01` | Register Initial Champion (v1 Baseline) | Base model metadata, benchmark hash, initial evaluation report | Creates `v1` champion entry in manifest; points active champion pointer to `v1`; status `CHAMPION`. | Unit / Positive |
| `TC-REG-VER-02` | Versioned Promotion & Pointer Update (v2) | Promotable candidate `cand_002`, lineage hashes, evaluation scorecard | Creates `v2` champion entry; records `previous_champion_version="v1"`; active pointer updated to `v2`. | Unit / Positive |
| `TC-REG-VER-03` | Full Lineage Metadata Auditing | Inspect registered champion version | Manifest contains: `model_id`, `base_model_hash`, `adapter_hash`, `dataset_hash`, `benchmark_hash`, `metrics`, `timestamp`. | Unit / Integrity |
| `TC-REG-VER-04` | Pointer Resolution & Active Champion Retrieval | Call `registry.get_active_champion()` | Resolves active pointer cleanly; returns complete `ChampionVersion` metadata and artifact path. | Unit / Positive |
| `TC-REG-VER-05` | In-Place Directory Overwrite Prevention | Attempt to force in-place overwrite of champion directory | Blocked by pointer mechanism; versioned directories remain isolated under immutable paths. | Unit / Security |
| `TC-REG-VER-06` | Path Traversal & Illegal ID Defense | Candidate ID with `../../` or malformed characters | Raises `SecurityViolationError`; path traversal is strictly blocked. | Unit / Security |
| `TC-REG-VER-07` | Registry Manifest Corruption Recovery & Lock | Concurrent manifest writes or malformed JSON simulation | Atomic file writing (`.tmp` rename) prevents corruption; raises `RegistryCorruptionError` if unrecoverable. | Unit / Concurrency |
| `TC-REG-VER-08` | Version History & Querying | Query version history across multiple promotions | Returns ordered chronological list of versions (`v1`, `v2`, `v3`) with full promotion decisions. | Unit / Positive |

---

### Category C: Canary Promotion, Health Check & Recoverable Rollback

| Test ID | Scenario | Input / Test Fixture | Expected Output / Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-CAN-ROL-01` | Canary Promotion & Passing Health Check | Promotable candidate entering canary stage; healthy probe responses | Status transitions `PROMOTABLE` $\rightarrow$ `CANARY` $\rightarrow$ `CHAMPION`; pointer updated; previous champion preserved. | Integration / E2E |
| `TC-CAN-ROL-02` | Canary Health Check Failure & Automatic Abort | Candidate fails runtime probe (e.g. inference timeout, runtime exception) | Canary fails; status transitions `CANARY` $\rightarrow$ `REVERTED`; pointer remains on active champion. | Integration / Negative |
| `TC-CAN-ROL-03` | Manual Rollback to Previous Champion | Active champion `v2` exhibits production issue; trigger `registry.rollback()` | Active pointer reverted to `v1`; status of `v2` updated to `ROLLED_BACK`; `RollbackEvent` logged in manifest. | Integration / E2E |
| `TC-CAN-ROL-04` | Multi-Step Rollback (v3 $\rightarrow$ v2 $\rightarrow$ v1) | Successive rollbacks across multiple historical versions | Pointer updates sequentially; each step validated and logged in `rollback_history`. | Integration / Boundary |
| `TC-CAN-ROL-05` | Rollback When No Previous Champion Exists | Trigger rollback on initial baseline `v1` | Raises `NoPreviousChampionError`; maintains current `v1` pointer safely. | Integration / Edge Case |
| `TC-CAN-ROL-06` | Rollback to Specific Historical Version Tag | Rollback with target `version="v1"` from `v3` | Validates target version exists and is healthy; sets pointer directly to `v1` with audit event. | Integration / Positive |
| `TC-CAN-ROL-07` | Full End-to-End Promotion & Rollback Lifecycle | Execute candidate evaluation $\rightarrow$ policy check $\rightarrow$ canary $\rightarrow$ champion $\rightarrow$ simulated anomaly $\rightarrow$ rollback | Entire lifecycle completes deterministically; 100% state consistency across filesystem and manifest. | Integration / E2E |

---

## 3. Definition of Done (DoD) Quality Gate
Before handoff to the Product Owner:
- [ ] 100% green test execution across all Unit and Integration tests.
- [ ] Zero unhandled exceptions, zero flaky tests, zero arbitrary sleep calls.
- [ ] All 3 user stories (17.1, 17.2, 17.3) fully covered by test suite.
