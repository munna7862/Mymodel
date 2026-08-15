# Sprint 10: Dream Reflection & Hypothesis Queue

## Sprint Metadata
- **Phase:** Phase 5 (Dream & Simulation Engine)
- **Sprint Goal:** Convert useful dream reflections into low-confidence hypotheses that enter the normal verification pipeline.

## User Stories & Acceptance Criteria

### Story 10.1: Dream Reflection
Analyze completed simulations for:
- novel patterns;
- unresolved questions;
- candidate explanations.

Produce 1–3 hypotheses where appropriate.

Every hypothesis must retain:
- source dream ID;
- parent memory references;
- `status = HYPOTHESIS`;
- initial confidence;
- provenance.

Do not force a hypothesis when the dream produced no useful insight.

### Story 10.2: Verification Queue
Route hypotheses to the Phase 6/evidence pipeline.

A hypothesis is **not** "validated" merely because it came from a dream.

## Dev Deliverables
- `src/nova/dreams/consolidator.py`
- `src/nova/learning/hypothesis_queue.py`
- `tests/unit/test_dream_reflection.py`

## Definition of Done
- [ ] Hypotheses retain dream provenance.
- [ ] Hypotheses remain separate from factual memory.
- [ ] Queue routing is deterministic.
- [ ] No automatic VERIFIED promotion.
- [ ] 100% test pass rate.
