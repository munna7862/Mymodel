# Sprint 18: Controlled Self-Improvement Engine (Prompts, Config & Code Candidates)

## Sprint Metadata
* **Phase:** Phase 11 (Controlled Self-Improvement)
* **Sprint Goal:** Enable NOVA to propose, test, and validate prompt optimizations, retrieval weight tuning, and sandboxed code candidates with human review guardrails.

---

## User Stories & Acceptance Criteria

### Story 18.1: Prompt & Retrieval Hyperparameter Tuning
* **As a** Metacognitive Layer,
* **I want to** analyze Error Journal clusters and optimize system prompts and memory weights,
* **So that** common reasoning mistakes are eliminated in subsequent interactions.
* **Acceptance Criteria:**
  1. Optimizes 5-factor memory weights against benchmark dataset.
  2. Measures accuracy delta before proposing configuration change.

### Story 18.2: Sandboxed Code Candidate Validation
* **As an** Agent,
* **I want to** write candidate helper script patches to a scratch sandbox directory and run `pytest`,
* **So that** new tools or optimizations are validated before human review.
* **Acceptance Criteria:**
  1. Executes tests in an isolated sandbox subprocess.
  2. Rejects broken patches; generates git diff proposals for valid improvements.

---

## Dev Deliverables & File Changes
* `src/nova/metacognition/prompt_optimizer.py`: Prompt tuning engine.
* `src/nova/metacognition/param_tuner.py`: Retrieval weight hyperparameter tuner.
* `src/nova/metacognition/code_sandbox.py`: Sandboxed test runner.
* `tests/unit/test_self_improvement.py`: Prompt optimization and code sandbox tests.

---

## Definition of Done (DoD)
- [ ] Retrieval tuning yields measurable benchmark score increase.
- [ ] Sandboxed test runner catches broken code candidates safely.
- [ ] 100% test pass rate.
