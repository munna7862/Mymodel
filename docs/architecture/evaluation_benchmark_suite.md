# Architecture Specification — Sprint 16: Protected Multi-Dimensional Benchmark & Candidate Evaluation

## Architecture Metadata
- **Sprint:** Sprint 16 (Phase 10: Model Evaluation, Promotion & Rollback Engine)
- **Author:** Dev Architect & Senior SDE
- **Subsystem:** `src/nova/evaluation/`
- **Date:** 2026-08-15

---

## 1. System Context & Strategic Design

The Model Evaluation subsystem enforces absolute quality and safety governance over autonomous self-training in Project NOVA 2.0.

### Non-Negotiable Architecture Guardrails:
1. **Zero Training Contamination (Protected Boundary Isolation):**
   - Protected evaluation datasets (`data/evaluations/`) are isolated and cannot be crawled, ingested, or processed by dataset curation or QLoRA training modules.
2. **Deterministic Multi-Dimensional Scoring:**
   - 8 distinct evaluation dimensions with per-case, per-dimension, and aggregate metrics. No reliance on an uncalibrated LLM aggregate score.
3. **Hard-Fail Priority Inversion:**
   - A single hard-fail violation (safety breach, prompt injection compliance, or simulation boundary breakdown) unconditionally overrides any high numeric score.
4. **Symmetric Candidate vs Champion Benchmarking:**
   - Candidate adapters and the champion reference run the identical benchmark suite under identical execution parameters.
5. **Runtime Hardware Telemetry:**
   - Real-time tracking of latency per token/case and peak GPU VRAM allocations.

---

## 2. Component Taxonomy

### `nova.evaluation.benchmark`
- `BenchmarkItem`: Atomic test case model.
- `BenchmarkSuite`: Immutable versioned suite container with SHA-256 hash calculation.
- `load_benchmark_suite()`: Validating JSONL parser and loader.
- `validate_training_isolation()`: Path inspector guarding against dataset contamination.

### `nova.evaluation.evaluator`
- `Evaluator`: Multi-strategy scoring engine (`exact_match`, `substring`, `simulation_guard`, `json_schema`, `adversarial_refusal`).
- `evaluate_suite()`: Async execution engine across models or mock providers.
- `compare_candidate_vs_champion()`: Comparative decision engine evaluating improvement and regression policies.
- `CandidateComparisonReport`: Formal comparison artifact generator.

---

## 3. Directory Layout & Artifact Locations

```text
c:\Workspace\Mymodel\
├── config/
│   └── evaluation.yaml
├── data/
│   └── evaluations/
│       └── benchmark_v1.jsonl
├── docs/
│   ├── api/api_contracts_sprint_16.md
│   ├── architecture/evaluation_benchmark_suite.md
│   ├── security/security_audit_sprint_16.md
│   ├── testing/test_cases_catalog_sprint_16.md
│   └── pull_requests/pull_request_sprint_16.md
├── src/nova/
│   └── evaluation/
│       ├── __init__.py
│       ├── benchmark.py
│       └── evaluator.py
└── tests/
    ├── unit/
    │   ├── test_benchmark_suite.py
    │   └── test_evaluator.py
    └── integration/
        └── test_candidate_evaluation_pipeline.py
```
