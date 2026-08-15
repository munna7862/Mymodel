# Phase 10 Plan: Model Evaluation, Promotion & Rollback Engine

## 1. Executive Objective
Build a multi-dimensional benchmarking and evaluation suite that rigorously evaluates newly trained candidate adapters against the active champion model, automatically promoting the candidate only if it improves without regressions, or safely discarding/rolling back otherwise.

---

## 2. Technical Architecture & Evaluation Dimensions
```text
                    CANDIDATE ADAPTER (From Phase 8/9)
                                   │
                                   ▼
                       BENCHMARK EVALUATION SUITE
  ├── Factuality & Knowledge Retention
  ├── Logical Reasoning & Multi-turn Coherence
  ├── Memory Precision & Recall
  ├── Personality Consistency & Alignment
  ├── Simulation Separation (Strict SIMULATION isolation check)
  └── Adversarial & Prompt Injection Defense
                                   │
                                   ▼
                     COMPARISON AGAINST CHAMPION
                                   │
                   ┌───────────────┴───────────────┐
                   ▼                               ▼
      Score Improved & No Regressions        Regression Detected
                   │                               │
                   ▼                               ▼
          PROMOTE TO CHAMPION              DISCARD CANDIDATE
    (models/champion/nova-vX)              (models/archive/ & Rollback)
```

---

## 3. Scope & Deliverables
1. **Benchmark Test Suite (`src/nova/evaluation/benchmark.py`):**
   * Curated test set of 100+ multi-dimensional prompts across factuality, reasoning, memory retention, simulation separation, and personality stability.
2. **Evaluator Engine (`src/nova/evaluation/evaluator.py`):**
   * Computes comparative scores and checks regression thresholds (e.g. Factual regression $< 2\%$, Overall improvement $> +3\%$).
3. **Promotion & Rollback Controller (`src/nova/training/promotion.py`):**
   * Atomic file system swap of `models/champion/` and Ollama Modelfile update on pass; automatic rollback on failure.
4. **Model Registry Metadata (`src/nova/training/model_registry.py`):**
   * Full ledger of tested candidates, benchmark metrics, adapter hashes, and promotion history.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] Evaluator detects simulated degradation in candidate and correctly issues a rejection.
- [ ] Evaluator detects genuine performance improvement and executes atomic champion promotion.
- [ ] Zero downtime or file corruption during promotion/rollback operations.
- [ ] Test suite covers regression detection thresholds and rollback safety mechanisms.
