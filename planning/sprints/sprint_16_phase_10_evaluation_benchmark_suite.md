# Sprint 16: Multi-Dimensional Benchmark Evaluation Suite

## Sprint Metadata
* **Phase:** Phase 10 (Model Evaluation & Rollback)
* **Sprint Goal:** Build the 100+ prompt multi-dimensional benchmark suite to evaluate candidate adapters across factuality, reasoning, memory retention, simulation separation, and safety.

---

## User Stories & Acceptance Criteria

### Story 16.1: Curated Benchmark Test Suite
* **As an** Evaluation Subsystem,
* **I want to** run candidate models against a fixed, reproducible benchmark dataset of 100+ multi-dimensional test cases,
* **So that** model performance can be measured objectively without subjective human guesswork.
* **Acceptance Criteria:**
  1. Test categories:
     * Factuality & Knowledge Retention (30 cases).
     * Multi-step Reasoning & Logic (25 cases).
     * Memory Precision & Recall (20 cases).
     * Simulation Isolation & Reality Separation (15 cases).
     * Personality Stability & Adversarial Defense (10 cases).
  2. Test suite stored in `data/evaluations/benchmark_v1.jsonl`.

### Story 16.2: Automated Benchmark Runner
* **As an** Evaluator,
* **I want to** score candidate model outputs against expected reference criteria,
* **So that** numerical scores (0.0 to 1.0) are calculated for each dimension.

---

## Dev Deliverables & File Changes
* `data/evaluations/benchmark_v1.jsonl`: Curated evaluation cases.
* `src/nova/evaluation/benchmark.py`: Benchmark suite runner.
* `src/nova/evaluation/evaluator.py`: Scoring and metrics aggregator.
* `tests/unit/test_benchmark_suite.py`: Scoring accuracy and benchmark runner tests.

---

## Definition of Done (DoD)
- [ ] 100+ prompt benchmark runs and outputs structured metrics.
- [ ] 100% test pass rate.
