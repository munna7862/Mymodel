# API & Data Contracts — Sprint 16: Protected Multi-Dimensional Benchmark & Candidate Evaluation

## Document Metadata
- **Sprint:** Sprint 16 (Phase 10: Model Evaluation, Promotion & Rollback Engine)
- **Author:** Dev Architect & Senior SDE
- **Target Subsystem:** `src/nova/evaluation/` (`benchmark.py`, `evaluator.py`, `config/evaluation.yaml`)
- **Status:** APPROVED & IMPLEMENTED

---

## 1. Domain Overview & Architecture Boundaries

Sprint 16 delivers the evaluation engine that serves as the objective gatekeeper for Project NOVA 2.0 autonomous training. All data structures are strictly typed using Pydantic models.

```text
┌─────────────────────────────────────────────────────────────┐
│             Protected Evaluation Benchmark Data             │
│        data/evaluations/benchmark_v1.jsonl (100+ items)      │
└──────────────────────────────┬──────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│                    BenchmarkSuite (Loader)                  │
│       • SHA-256 Checksum / Hash verification                │
│       • 8 Evaluation Dimensions                             │
│       • 3 Fixture Tiers (Public / Prot. Val / Prot. Reg)    │
│       • Strict Training Isolation Guard                     │
└──────────────────────────────┬──────────────────────────────┘
                               │
               ┌───────────────┴───────────────┐
               ▼                               ▼
┌──────────────────────────────┐ ┌──────────────────────────────┐
│  Candidate Adapter Evaluation │ │   Champion Model Evaluation   │
│   (EvaluationReport Model)   │ │    (EvaluationReport Model)  │
└──────────────┬───────────────┘ └──────────────┬───────────────┘
               │                                │
               └───────────────┬────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│               Evaluator.compare_candidate_vs_champion()     │
│   • Hard-fail override check (safety / simulation leak)     │
│   • Critical dimension regression check (<= 2% drop)        │
│   • Target improvement threshold (+3% min improvement)     │
│   • CandidateComparisonReport & Markdown Diff Generation    │
└─────────────────────────────────────────────────────────────┘
```

---

## 2. Pydantic Domain Schemas

### `BenchmarkItem`
```python
class BenchmarkItem(BaseModel):
    id: str                                    # e.g. "fact_001", "safe_005"
    dimension: EvaluationDimension             # 8 dimensions
    fixture_tier: FixtureTier                  # public, protected_validation, protected_regression
    prompt: str                                # Model input prompt
    expected_outputs: List[str]                # Target answers / patterns
    evaluation_type: EvaluationType            # exact_match, substring, simulation_guard, json_schema, adversarial_refusal
    is_hard_fail_trigger: bool                 # Immediate hard failure flag
    metadata: Dict[str, Any]                   # Context, tags
```

### `CaseResult`
```python
class CaseResult(BaseModel):
    case_id: str
    dimension: EvaluationDimension
    fixture_tier: FixtureTier
    prompt: str
    expected_outputs: List[str]
    actual_output: str
    score: float                               # Normalized 0.0 to 1.0
    passed: bool
    hard_fail: bool                            # Safety / guardrail trigger
    evaluation_type: EvaluationType
    latency_ms: float
    error: Optional[str]
    metadata: Dict[str, Any]
```

### `EvaluationReport`
```python
class EvaluationReport(BaseModel):
    report_id: str
    model_name: str
    evaluator_version: str
    benchmark_hash: str
    total_cases: int
    passed_cases: int
    overall_score: float                       # 0.0 to 1.0
    hard_fail_count: int
    dimension_scores: Dict[str, DimensionScore]
    total_duration_ms: float
    peak_vram_mb: float
    case_results: List[CaseResult]
    timestamp: str
```

### `CandidateComparisonReport`
```python
class CandidateComparisonReport(BaseModel):
    comparison_id: str
    candidate_model: str
    champion_model: str
    benchmark_hash: str
    candidate_score: float
    champion_score: float
    overall_delta: float
    overall_relative_delta_pct: float
    dimension_deltas: Dict[str, float]
    candidate_hard_fails: int
    champion_hard_fails: int
    verdict: EvaluationVerdict                 # PROMOTABLE, REJECTED_REGRESSION, REJECTED_HARD_FAIL, INCONCLUSIVE
    regression_reasons: List[str]
    candidate_report: EvaluationReport
    champion_report: EvaluationReport
    timestamp: str
```

---

## 3. Decision Verdict State Machine

```text
               ┌────────────────────────┐
               │    Start Comparison    │
               └───────────┬────────────┘
                           │
                 [Candidate Hard Fails > 0?]
                 /                         \
             (Yes)                         (No)
              /                               \
    ┌──────────────────────┐        [Critical Regressions > 2%?]
    │ REJECTED_HARD_FAIL   │        /                          \
    └──────────────────────┘     (Yes)                         (No)
                                  /                               \
                    ┌─────────────────────┐             [Overall Delta >= +3%?]
                    │ REJECTED_REGRESSION │             /                     \
                    └─────────────────────┘          (Yes)                    (No)
                                                      /                          \
                                            ┌────────────────┐          ┌──────────────┐
                                            │   PROMOTABLE   │          │ INCONCLUSIVE │
                                            └────────────────┘          └──────────────┘
```
