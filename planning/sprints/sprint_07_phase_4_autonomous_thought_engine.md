# Sprint 07: Autonomous Thought Engine & Structured Cycles

## Sprint Metadata
- **Phase:** Phase 4 (Autonomous Thought Engine)
- **Sprint Goal:** Build a bounded thought engine that explores unresolved questions without recursive runaway behavior.

## User Stories & Acceptance Criteria

### Story 7.1: Structured Thought Cycle

```text
Seed
 → Memory Retrieval
 → Hypothesis
 → Self-Critique
 → Alternatives
 → Evidence Assessment
 → Next Question
```

Persist structured conclusions, evidence references and metadata.

Do not persist hidden/raw chain-of-thought as durable training data.

### Story 7.2: Budgets & Circuit Breakers
Initial defaults:
- `max_cycles = 5`
- `max_generated_tokens = 4000`
- configurable wall-clock timeout

Also detect repeated states and support cancellation.

## Dev Deliverables
- `src/nova/agent/thought_engine.py`
- `src/nova/memory/thought_models.py`
- `tests/unit/test_thought_engine.py`

## Definition of Done
- [ ] Thought cycle terminates under all configured limits.
- [ ] Repeated states are detected.
- [ ] Cancellation works.
- [ ] Structured thought records persist.
- [ ] No simulation/factual state contamination.
- [ ] 100% test pass rate.
