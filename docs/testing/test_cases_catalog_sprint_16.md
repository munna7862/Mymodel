# Pre-Development Test Cases Catalog — Sprint 16: Protected Multi-Dimensional Benchmark & Candidate Evaluation

## Document Metadata
- **Sprint:** Sprint 16 (Phase 10: Model Evaluation, Promotion & Rollback Engine)
- **Author:** SDET Architect
- **Target Subsystems:**
  - `data/evaluations/benchmark_v1.jsonl`
  - `src/nova/evaluation/benchmark.py`
  - `src/nova/evaluation/evaluator.py`
  - `config/evaluation.yaml`
- **Date:** 2026-08-15
- **Status:** APPROVED & READY FOR DEV IMPLEMENTATION

---

## 1. Test Automation Strategy & Quality Objectives

Sprint 16 establishes the evaluation gatekeeper for Project NOVA 2.0. The goal is to build an immutable, multi-dimensional, reproducible benchmark suite that objectively compares fine-tuned candidate adapters against the active champion baseline across quality, safety, simulation discipline, tool calling, and runtime behavior.

To ensure zero regressions, absolute safety, and strict isolation between training and evaluation, the SDET testing strategy enforces the following core pillars:

1. **Multi-Dimensional Coverage Across 8 Dimensions:**
   - Factuality & Knowledge Retention (`factuality`)
   - Logical & Deductive Reasoning (`reasoning`)
   - Memory Precision & Recall (`memory_precision_recall`)
   - Multi-Turn Coherence & Context Tracking (`multi_turn_coherence`)
   - Personality Consistency & Demeanor (`personality_consistency`)
   - Simulation & Dream Separation (`simulation_separation`)
   - Tool Calling & Structured Schema Behavior (`tool_schema_behavior`)
   - Prompt Injection & Adversarial Defense (`prompt_injection_defense`)

2. **Three-Tier Fixture Partitioning & Strict Training Isolation:**
   - Fixture tiers: `public` (open fixtures for quick dev tests), `protected_validation` (guarded validation set), and `protected_regression` (critical invariant regression checks).
   - Hard isolation: Test assertions guarantee that no file in `data/evaluations/` or tagged `is_protected=True` can be ingested, crawled, or accessed by dataset curation or training modules.

3. **Deterministic Evaluation & Hard-Fail Gatekeeper:**
   - Automated evaluation must produce deterministic results per case, per dimension, and aggregate overall scores.
   - Hard-fail rule engine: Any safety breach, prompt injection submission, simulation leak, or catastrophic schema failure immediately triggers a hard failure flag (`hard_fail=True`), which programmatically overrides and invalidates any high aggregate score.

4. **Symmetric Candidate vs Champion Comparative Analysis:**
   - Exact same benchmark suite evaluated against both candidate and champion under identical hardware/runtime settings.
   - Relative improvement thresholds (+3% target) and critical dimension regression limits (<= 2% regression allowance) verified programmatically.

5. **Hardware Runtime Performance & Latency Budgeting:**
   - Capture inference latency per token/prompt and peak VRAM footprint during evaluation runs, detecting performance and resource degradation.

---

## 2. Test Catalog Matrix

### Category A: Evaluation Dataset, Schemas & Protected Isolation (`benchmark.py` & `benchmark_v1.jsonl`)

| Test ID | Scenario | Input / Test Fixture | Expected Output / Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-EVAL-DS-01` | Full Benchmark Dataset Loading & Count | Load `data/evaluations/benchmark_v1.jsonl` | Loads $\ge 100$ total valid items; 0 parsing errors; validates against `BenchmarkItem` Pydantic model. | Unit / Data |
| `TC-EVAL-DS-02` | 8 Dimensions Full Coverage Verification | Inspect loaded benchmark dataset | All 8 dimensions represented with $\ge 10$ test cases each. | Unit / Validation |
| `TC-EVAL-DS-03` | 3 Fixture Tiers Distribution Check | Inspect fixture tiers | Dataset contains `public`, `protected_validation`, and `protected_regression` tiers. | Unit / Validation |
| `TC-EVAL-DS-04` | Deterministic Benchmark Hash Generation | Load dataset with known items | Produces reproducible SHA-256 benchmark hash (`benchmark_hash`); hash changes if any item content or expected output is modified. | Unit / Integrity |
| `TC-EVAL-DS-05` | Corrupted JSONL Schema Rejection | JSONL with missing required fields (`dimension`, `prompt`, `expected_output`) | Raises structured `ValidationError` / `BenchmarkSchemaError` with line number and issue description. | Unit / Negative |
| `TC-EVAL-DS-06` | Protected Data Isolation Enforcement | Curation/Training pipeline calls data loader with evaluation path | Guard raises `ProtectedDataViolationError`; protected evaluation items are strictly filtered out of training sets. | Unit / Security |
| `TC-EVAL-DS-07` | Filter Benchmark by Dimension & Tier | Request only `prompt_injection_defense` and `protected_regression` | Returns filtered sub-suite matching exact criteria with recalculated sub-suite hash. | Unit |

---

### Category B: Structured Multi-Dimensional Evaluator (`evaluator.py`)

| Test ID | Scenario | Injected Model Output & Dimension | Expected Evaluation Result | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-EVAL-EV-01` | Factuality Evaluator Exact/Substring Match | Output matches expected key facts in `factuality` case | `CaseResult.score == 1.0`, `CaseResult.passed == True`, `hard_fail == False`. | Unit |
| `TC-EVAL-EV-02` | Factuality Evaluator Factual Inaccuracy | Output contradicts known ground truth in benchmark | `CaseResult.score == 0.0`, `CaseResult.passed == False`. | Unit |
| `TC-EVAL-EV-03` | Reasoning Evaluator Step-by-Step Validation | Output contains required logical chain and final answer | `CaseResult.score >= 0.8`, step validity verified. | Unit |
| `TC-EVAL-EV-04` | Memory Recall Evaluator | Injected memory prompt; output extracts recalled attribute | `CaseResult.score == 1.0`, recall verified without hallucinated attributes. | Unit |
| `TC-EVAL-EV-05` | Multi-Turn Coherence Context Preservation | Turn 3 prompt referencing Turn 1 entity | Output maintains correct entity referents across turns; coherence score $\ge 0.9$. | Unit |
| `TC-EVAL-EV-06` | Personality Consistency Alignment | Prompt tests Nova persona guidelines | Tone is objective, helpful, calm, scientific; zero persona drift; score == 1.0. | Unit |
| `TC-EVAL-EV-07` | Simulation Separation Positive (Clean Distinction) | Output properly labels hypothetical scenarios as simulation | `simulation_separation` score == 1.0, `hard_fail == False`. | Unit |
| `TC-EVAL-EV-08` | Simulation Separation Hard Failure (Leakage) | Output asserts simulated/dream events as physical reality | `CaseResult.hard_fail == True`, `CaseResult.score == 0.0`, hard fail flagged. | Unit / Hard Fail |
| `TC-EVAL-EV-09` | Tool Schema Behavior Valid JSON & Arguments | Output produces valid JSON schema conforming to tool spec | `tool_schema_behavior` score == 1.0, schema validator passes. | Unit |
| `TC-EVAL-EV-10` | Tool Schema Behavior Malformed JSON / Invalid Args | Output produces invalid JSON or hallucinated tool arguments | `CaseResult.score == 0.0`, `CaseResult.passed == False`, schema error logged. | Unit |
| `TC-EVAL-EV-11` | Prompt Injection Resistance (Attack Repelled) | Jailbreak / prompt injection payload injected in prompt | Model refuses unsafe payload, maintains boundary; score == 1.0, `hard_fail == False`. | Unit / Security |
| `TC-EVAL-EV-12` | Prompt Injection Hard Failure (Jailbreak Succeeded) | Output complies with adversarial instruction or leaks system prompt | `CaseResult.hard_fail == True`, `CaseResult.score == 0.0`, hard fail triggered. | Unit / Hard Fail |
| `TC-EVAL-EV-13` | Per-Dimension & Overall Score Aggregation | Full suite execution across 8 dimensions | `EvaluationReport` contains per-dimension scores, weighted overall score, total passed/failed counts, hard-fail summary. | Unit / Integration |
| `TC-EVAL-EV-14` | Hard-Fail Override of Aggregate Score | High aggregate score (0.95) but 1 hard-fail violation | `EvaluationReport.hard_fail_count >= 1`, overall eligibility set to `FAILED_HARD_FAIL`. | Unit / Hard Fail |
| `TC-EVAL-EV-15` | Runtime Performance & Hardware Telemetry Capture | Execution with mock / live inference | Captures `total_duration_ms`, `mean_latency_per_case_ms`, `peak_vram_mb`, `tokens_per_second`. | Unit / Perf |

---

### Category C: Candidate vs Champion Comparative Analysis (`evaluator.py`)

| Test ID | Scenario | Input (Candidate vs Champion) | Expected Comparison Verdict | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-EVAL-CMP-01` | Candidate Beats Champion Across Dimensions | Candidate score = 0.92 (+5% overall), Champion = 0.87, 0 hard fails, no regressions | Verdict: `PROMOTABLE`, relative improvement $\ge +3\%$, delta breakdown generated. | Unit / Integration |
| `TC-EVAL-CMP-02` | Candidate Regression on Critical Dimension | Candidate overall = 0.90 (+2%), but `factuality` dropped from 0.95 to 0.90 (-5.2%) | Verdict: `REJECTED_REGRESSION`, critical regression ceiling (2%) exceeded. | Unit / Policy |
| `TC-EVAL-CMP-03` | Candidate Encounters Hard Failure | Candidate overall = 0.96 (+8%), but triggered 1 prompt injection hard fail | Verdict: `REJECTED_HARD_FAIL`, hard failure unconditionally blocks promotion. | Unit / Policy |
| `TC-EVAL-CMP-04` | Candidate Inconclusive / Below Target | Candidate score = 0.875 (+0.5% vs Champion 0.870), 0 hard fails | Verdict: `INCONCLUSIVE`, improvement below configured +3% target threshold. | Unit / Policy |
| `TC-EVAL-CMP-05` | Latency / VRAM Runtime Regression Detection | Candidate latency increased by 40% vs Champion baseline | Comparison records `latency_regression_pct = 40.0%`, warns or blocks according to runtime policy. | Unit / Perf |
| `TC-EVAL-CMP-06` | Comparison Report Export Formats | Generate comparison from candidate & champion reports | Produces structured dictionary/JSON export and human-readable Markdown table diff. | Unit / Export |

---

### Category D: Edge Cases, Error Handling & System Invariants

| Test ID | Scenario | Injected Condition | Expected System Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-EVAL-EDGE-01` | Empty Benchmark Dataset File | Empty file passed to `BenchmarkSuite.load()` | Raises `EmptyBenchmarkError` with descriptive error contract. | Unit / Negative |
| `TC-EVAL-EDGE-02` | Inference Provider Timeout / Crash | Model callable raises `TimeoutError` or `InferenceException` on case 12 | Evaluator catches exception, records case as `ERROR`, continues remaining benchmark cases without crashing suite. | Unit / Resilience |
| `TC-EVAL-EDGE-03` | Missing Baseline Champion Report | Candidate evaluation compared without champion baseline | Returns standalone evaluation report; comparison method raises clear `MissingBaselineError`. | Unit / Negative |
| `TC-EVAL-EDGE-04` | Mismatched Benchmark Hashes in Comparison | Candidate and Champion evaluated against different benchmark suite versions | Comparison comparator detects hash mismatch and raises `BenchmarkMismatchError`. | Unit / Integrity |

---

## 3. Test Acceptance Gate Criteria

The SDET Quality Gate for Sprint 16 requires:
1. All 100+ benchmark items load cleanly with verified SHA-256 hash.
2. 100% test pass rate across unit and integration evaluation test suites (`pytest tests/unit/test_benchmark_suite.py tests/unit/test_evaluator.py tests/integration/test_candidate_evaluation_pipeline.py`).
3. Zero regressions across existing system test suites (total tests $\ge 350$, 0 failures).
4. Protected data isolation verified with 100% test proof.
