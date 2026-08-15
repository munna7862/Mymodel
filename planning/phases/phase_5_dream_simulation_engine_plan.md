# Phase 5 Plan: Dream & Simulation Engine

## 1. Executive Objective

Build a bounded simulation system for counterfactual exploration, creative synthesis and unresolved-question exploration.

Dreams are experiments, not facts.

## 2. Isolation Contract

Every dream artifact must carry:

```text
is_simulation = true
status = SIMULATION
dream_id
parent_memory_refs
```

The database layer must reject a dream record that attempts to write itself as `VERIFIED`.

## 3. Pipeline

```text
Memory concepts + unresolved questions
          ↓
Novelty seed
          ↓
Scenario generator
          ↓
Bounded simulation
          ↓
Reflection
          ↓
Interesting insight
          ↓
HYPOTHESIS candidate
          ↓
Phase 3/6 verification pipeline
```

## 4. Important Boundary

Dream reflection may produce a hypothesis.

It may not:

- update verified facts;
- modify model weights;
- change identity;
- bypass verification.

## 5. Sprint 9A

- dream schema;
- scenario generator;
- simulation isolation.

## 6. Sprint 9B

- bounded simulator;
- reflection;
- hypothesis queue.

## 7. Sprint 10A

- retrieval isolation;
- explicit `include_simulations`;
- contamination tests.

## 8. Sprint 10B

- autonomous/manual triggers;
- persistence;
- metrics.

## 9. Acceptance Gate

- [ ] 100% dream records are tagged SIMULATION.
- [ ] Normal factual retrieval excludes dreams.
- [ ] Reflection creates hypotheses only.
- [ ] Hypotheses enter verification rather than factual memory.
- [ ] Token/cycle/time budgets are enforced.
- [ ] 100% Phase 5 tests pass.
