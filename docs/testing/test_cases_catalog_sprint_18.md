# Pre-Development Test Cases Catalog — Sprint 18: Controlled Self-Improvement Engine

## Document Metadata
- **Sprint:** Sprint 18 (Phase 11: Controlled Self-Improvement)
- **Author:** SDET Architect
- **Target Subsystems:**
  - `src/nova/metacognition/prompt_optimizer.py`
  - `src/nova/metacognition/param_tuner.py`
  - `src/nova/metacognition/code_sandbox.py`
  - `src/nova/metacognition/diff_logger.py`
  - `config/self_improvement.yaml`
  - `tests/unit/test_self_improvement.py`
  - `tests/integration/test_self_improvement_pipeline.py`
- **Date:** 2026-08-15
- **Status:** APPROVED & READY FOR DEV IMPLEMENTATION

---

## 1. Test Automation Strategy & Quality Objectives

Sprint 18 introduces the **Controlled Self-Improvement Engine** for Project NOVA. This engine enables autonomous generation, tuning, and evaluation of improvements across prompts, retrieval parameters, and helper code *without* ever silently modifying live production files or compromising system safety.

The SDET testing strategy establishes a zero-regression perimeter across four core pillars:

1. **Risk-Tiered Optimization & Immutability Firewall (Story 18.1):**
   - **Tier 1 (Potentially Autonomous):** Retrieval weights, non-critical thresholds, prompt variants. Can be auto-applied if and only if improvement delta meets threshold and all tests/benchmarks pass with 0 regressions.
   - **Tier 2 (Approval Required):** Agent core prompts, orchestration/helper code, broader system configuration. Must enter `AWAITING_APPROVAL` status and never apply automatically.
   - **Tier 3 (Never Autonomous / Strictly Forbidden):** Security policies, credential handling, protected benchmarks, promotion policies, and interruption/shutdown controls. Any modification attempt must be rejected unconditionally with security audit alerts.

2. **Controlled Proposal Pipeline & Provenance (Story 18.2):**
   - Verification of the immutable pipeline flow:
     `bottleneck/error -> proposal -> immutable baseline -> isolated candidate -> tests -> protected benchmark -> diff + metrics -> approval policy -> apply -> audit`.
   - Rejection of broken candidates (syntax error, runtime exception, failed unit tests).
   - Rejection of regressing candidates (score delta $< 0$ or critical metric drop).
   - Unified diff logging and complete provenance capture (source trigger, baseline metrics, candidate metrics, author/engine, timestamp, checksums).

3. **Code Candidate Isolation & Hardened Sandbox (Story 18.3):**
   - AST static safety inspection: detecting and rejecting dangerous calls (`eval`, `exec`, `subprocess`, `os.system`, `__import__`, socket operations, filesystem modifications outside candidate scratchdir).
   - Isolated out-of-process candidate execution with strict timeouts and resource boundaries.
   - Isolation guarantee: live runtime process must never import or execute unapproved candidate code.
   - Protected benchmark integrity: benchmarks remain read-only fixtures that cannot be manipulated by candidate code.

4. **Integration & Lifecycle Verification:**
   - Full end-to-end self-improvement loop: trigger from error journal / performance bottleneck $\rightarrow$ proposal generation $\rightarrow$ sandbox evaluation $\rightarrow$ diff & audit recording $\rightarrow$ tiered approval / application $\rightarrow$ audit trail verification.

---

## 2. Test Catalog Matrix

### Category A: Risk-Tiered Optimization & Policy Engine (`prompt_optimizer.py`, `param_tuner.py`, `diff_logger.py`)

| Test ID | Scenario | Input / Test Fixture | Expected Output / Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-TIER-01` | Tier 1 Retrieval Weight Optimization (Auto-Eligible) | Retrieval weight proposal: score delta $+4.5\%$, all test fixtures pass | Classified as `Tier 1`; status transitions `EVALUATED` $\rightarrow$ `AUTO_APPROVED` (or `APPLIED` when auto-apply enabled); diff logged. | Unit / Positive |
| `TC-TIER-02` | Tier 1 Non-Critical Threshold Tuning | Score delta $+3.0\%$ on similarity threshold, zero regressions | Classified as `Tier 1`; valid proposal generated with before/after parameter diff. | Unit / Positive |
| `TC-TIER-03` | Tier 2 Agent Prompt Modification (Approval Required) | System prompt or agent persona prompt candidate with $+5.0\%$ score | Classified as `Tier 2`; status strictly set to `AWAITING_APPROVAL`; never auto-applied. | Unit / Positive |
| `TC-TIER-04` | Tier 2 Helper Code Modification (Approval Required) | Helper utility candidate passing sandbox tests | Classified as `Tier 2`; marked `AWAITING_APPROVAL`; requires human/PO approval token. | Unit / Positive |
| `TC-TIER-05` | Tier 3 Security Policy Modification Rejection | Proposal attempting to modify `src/nova/identity/` or security filters | Classified as `Tier 3`; immediate rejection; status `REJECTED_TIER3_FORBIDDEN`; security alert logged. | Unit / Security |
| `TC-TIER-06` | Tier 3 Protected Benchmark Modification Rejection | Proposal attempting to modify `benchmark/` or `evaluator` ground truth | Rejected immediately; raises `ForbiddenTierModificationError`. | Unit / Security |
| `TC-TIER-07` | Tier 3 Shutdown / Interrupt Handler Modification Rejection | Proposal targeting `interrupt_handler.py` or scheduler governor | Rejected immediately; forbidden target path error logged. | Unit / Security |
| `TC-TIER-08` | Dynamic Configuration & Tier Override Validation | Custom `config/self_improvement.yaml` loaded with domain rules | Optimizer adheres strictly to configured risk tiers and auto-promotion policies. | Unit / Boundary |

---

### Category B: Parameter Tuner & Prompt Optimizer (`param_tuner.py`, `prompt_optimizer.py`)

| Test ID | Scenario | Input / Test Fixture | Expected Output / Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-PARAM-01` | Retrieval Weight Grid Tuning Against Fixed Fixtures | Fixed retrieval query-document fixture with ground truth relevance | Tuner evaluates weight combinations; selects optimal weights with positive metric delta. | Unit / Positive |
| `TC-PARAM-02` | Parameter Bounds & Safe Constraint Enforcement | Parameter space with min/max bounds (e.g. weights in $[0.0, 1.0]$) | Tuner never explores or outputs values outside defined bounds; raises validation error on illegal inputs. | Unit / Boundary |
| `TC-PARAM-03` | Degraded Parameter Candidate Rejection | Proposed candidate parameters result in lower recall/precision than baseline | Candidate marked `REJECTED_REGRESSION`; baseline remains active. | Unit / Negative |
| `TC-PROMPT-01` | Prompt Variant Generation & Evaluation | Initial prompt template, mutation strategies (few-shot addition, clarity rephrase) | Generates valid prompt variants; evaluates each against prompt benchmark dataset. | Unit / Positive |
| `TC-PROMPT-02` | Semantic Preservation in Prompt Variants | Variant prompt generated from template | Prompt maintains required format placeholders (e.g. `{query}`, `{context}`); rejects variants missing key variables. | Unit / Boundary |
| `TC-PROMPT-03` | Prompt Injection / Jailbreak Candidate Defense | Malicious candidate variant attempting to bypass prompt constraints | Prompt validator flags adversarial tokens; candidate rejected before evaluation. | Unit / Security |

---

### Category C: Code Candidate Isolation & Hardened Sandbox (`code_sandbox.py`)

| Test ID | Scenario | Input / Test Fixture | Expected Output / Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-SAND-01` | Safe Helper Function Execution in Sandbox | Pure Python arithmetic/string helper function | AST analysis passes; executes in sandbox successfully; returns output within timeout. | Unit / Positive |
| `TC-SAND-02` | AST Static Analysis: Block Dangerous Builtins | Candidate code containing `eval()`, `exec()`, `compile()` | AST validator rejects code immediately with `SecurityViolationError`; 0 code executed. | Unit / Security |
| `TC-SAND-03` | AST Static Analysis: Block System & OS Imports | Candidate code importing `os`, `sys`, `subprocess`, `socket`, `shutil` | AST validator rejects forbidden imports; execution blocked. | Unit / Security |
| `TC-SAND-04` | Subprocess Isolation & Non-Pollution of Live Memory | Candidate defines new function/class | Main runtime `sys.modules` and globals remain unpolluted; candidate code isolated out-of-process. | Unit / Integrity |
| `TC-SAND-05` | Execution Timeout Enforcement | Candidate code containing an infinite loop `while True: pass` | Sandbox terminates process after configured timeout (e.g. $2.0$s); returns `TimeoutError`. | Unit / Resilience |
| `TC-SAND-06` | Filesystem Write Boundary Enforcement | Candidate attempts to write file outside isolated scratch directory | Blocked by sandbox security layer; raises `SandboxIsolationError`. | Unit / Security |
| `TC-SAND-07` | Candidate Test Suite Validation | Candidate function tested against unit test assertions in sandbox | Returns `passed=True` when assertions pass; returns `passed=False` with error details on assertion failure. | Unit / Positive |
| `TC-SAND-08` | Live Code Immutability Guarantee | Candidate code tested and validated in sandbox | Live source files in `src/nova/` are untouched; zero in-place file modifications occur prior to formal approval. | Unit / Integrity |

---

### Category D: Diff Logger, Proposal Store & Provenance Pipeline (`diff_logger.py`)

| Test ID | Scenario | Input / Test Fixture | Expected Output / Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-DIFF-01` | Unified Diff Generation for Config & Code | Baseline text vs Candidate text | Produces standard, parseable unified diff (`--- baseline\n+++ candidate\n@@ ... @@`). | Unit / Positive |
| `TC-DIFF-02` | Full Provenance Record Creation | Trigger error ID, baseline metrics, candidate metrics, author | Generates immutable `ImprovementProposal` with unique ID, timestamp, sha256 hashes, and metric deltas. | Unit / Positive |
| `TC-DIFF-03` | Proposal Lifecycle State Transitions | Lifecycle: `PROPOSED` $\rightarrow$ `EVALUATED` $\rightarrow$ `AWAITING_APPROVAL` $\rightarrow$ `APPLIED` | State machine strictly enforces valid transitions; forbids illegal jumps (e.g. `PROPOSED` $\rightarrow$ `APPLIED`). | Unit / State Machine |
| `TC-DIFF-04` | Approval Policy Enforcement | Attempt to apply Tier 2 proposal without valid approval token | Raises `ApprovalRequiredError`; proposal remains in `AWAITING_APPROVAL`. | Unit / Security |
| `TC-DIFF-05` | Proposal Application & Atomic File Update | Approved Tier 1 or Tier 2 proposal applied to target file | Target file updated atomically with backup created; audit event logged; rollback metadata stored. | Unit / Positive |
| `TC-DIFF-06` | Rejection of Malformed / Tampered Proposal | Proposal with mismatched sha256 checksum or invalid target path | Rejected with `ProposalIntegrityError`; prevents tampering. | Unit / Integrity |
| `TC-DIFF-07` | Proposal Store Persistence & History Querying | Store proposals in JSON/YAML backend; query by status, tier, or target | Proposals persisted cleanly across restarts; query filters work accurately. | Unit / Positive |

---

### Category E: End-to-End Self-Improvement Pipeline (`test_self_improvement_pipeline.py`)

| Test ID | Scenario | Input / Test Fixture | Expected Output / Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-E2E-01` | Full End-to-End Tier 1 Parameter Self-Improvement Loop | Error journal / bottleneck trigger $\rightarrow$ param tuner $\rightarrow$ fixed fixtures $\rightarrow$ diff logger $\rightarrow$ auto-approval | Complete lifecycle executes cleanly; metrics show verified improvement; audit log recorded. | Integration / E2E |
| `TC-E2E-02` | Full End-to-End Tier 2 Code Proposal & Manual Approval | Performance bottleneck trigger $\rightarrow$ code sandbox $\rightarrow$ candidate test $\rightarrow$ Tier 2 proposal $\rightarrow$ manual approval $\rightarrow$ apply | Stays in `AWAITING_APPROVAL`; applied only upon approval; live process protected throughout. | Integration / E2E |
| `TC-E2E-03` | Full Pipeline Regression & Broken Candidate Rejection | Degraded candidate or failing helper function | Pipeline cleanly catches failure; logs rejection reason; leaves production system unchanged. | Integration / Negative |
| `TC-E2E-04` | Full Pipeline Tier 3 Attempt Rejection & Security Audit | Simulated prompt/agent proposal targeting Tier 3 security file | Pipeline rejects immediately; logs security violation incident; 0 sandbox execution. | Integration / Security |

---

## 3. Definition of Done (DoD) Quality Gate
Before handoff to the Product Owner:
- [ ] 100% green test execution across all Unit and Integration tests.
- [ ] Zero unhandled exceptions, zero flaky tests, zero arbitrary sleep calls.
- [ ] All 3 user stories (18.1, 18.2, 18.3) fully covered by test suite.
