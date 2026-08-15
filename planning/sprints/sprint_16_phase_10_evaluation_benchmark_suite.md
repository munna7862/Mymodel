# Sprint 16: Protected Multi-Dimensional Benchmark & Candidate Evaluation

## Sprint Metadata
- **Phase:** Phase 10 (Model Evaluation & Rollback)
- **Sprint Goal:** Build a reproducible, protected evaluation suite that compares candidates across quality, safety and runtime behavior.

## User Stories & Acceptance Criteria

### Story 16.1: Evaluation Dataset
Start with 100+ cases across:
- factuality/knowledge retention;
- reasoning;
- memory precision/recall;
- multi-turn coherence;
- personality consistency;
- simulation separation;
- tool/schema behavior;
- prompt injection/adversarial defense.

Use:
- public/dev fixtures;
- protected validation;
- protected regression cases.

The exact case counts are configurable; coverage matters more than an arbitrary fixed allocation.

### Story 16.2: Structured Evaluation
Produce:
- per-case result;
- per-dimension score;
- overall score;
- hard-fail flags;
- latency/VRAM metrics;
- evaluator version;
- benchmark hash.

Do not rely only on an LLM-generated aggregate score.

### Story 16.3: Candidate vs Champion
Run the exact same protected benchmark against both candidate and champion.

## Dev Deliverables
- `data/evaluations/benchmark_v1.jsonl`
- `src/nova/evaluation/benchmark.py`
- `src/nova/evaluation/evaluator.py`
- `tests/unit/test_benchmark_suite.py`

## Definition of Done
- [ ] 100+ benchmark cases execute reproducibly.
- [ ] Protected evaluation data is inaccessible to training pipeline.
- [ ] Candidate/champion comparison is generated.
- [ ] Hard failures override aggregate scores.
- [ ] Runtime regressions are recorded.
- [ ] 100% test pass rate.
