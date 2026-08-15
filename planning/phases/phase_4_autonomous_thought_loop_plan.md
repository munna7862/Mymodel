# Phase 4 Plan: Autonomous Thought Engine & Self-Criticism

## 1. Executive Objective

Implement bounded autonomous thought experiments using structured cognitive cycles rather than recursive self-feeding.

The engine must be usable manually in Phase 4 and schedulable later by Phase 9.

## 2. Pipeline

```text
Seed / unresolved question
        ↓
Memory retrieval
        ↓
Hypothesis
        ↓
Self-critique
        ↓
Alternative hypotheses
        ↓
Evidence assessment
        ↓
Confidence
        ↓
Next research question
        ↓
Persist thought record
```

## 3. Thought Record

```text
thought_id
seed
hypothesis
counterarguments
alternatives
evidence_refs
confidence
status
next_question
cycle_count
token_count
created_at
```

Do not store hidden chain-of-thought as training data. Store concise conclusions, evidence references, critiques, and structured metadata.

## 4. Bounds

Initial defaults:

```text
max_cycles = 5
max_generated_tokens = 4000
max_wall_time = configurable
```

Add:

- cancellation;
- repeated-state detection;
- budget exhaustion;
- user-interrupt handling.

## 5. Scheduler Boundary

Phase 4 must not depend directly on Windows idle detection.

Expose:

```text
ThoughtEngine.run()
```

Phase 9 later decides when to invoke it.

## 6. Sprint 7A

- thought data model;
- cycle orchestrator;
- memory retrieval.

## 7. Sprint 7B

- self-critic;
- alternative generation;
- confidence updates.

## 8. Sprint 8A

- circuit breakers;
- cancellation;
- duplicate-state detection.

## 9. Sprint 8B

- persistence;
- evaluation fixtures;
- manual CLI trigger.

## 10. Acceptance Gate

- [ ] Thought cycles terminate deterministically under configured limits.
- [ ] Self-critic identifies unsupported claims in test fixtures.
- [ ] Repeated states are detected.
- [ ] User cancellation stops the cycle.
- [ ] Thought records persist.
- [ ] No simulation/factual status contamination.
- [ ] 100% Phase 4 tests pass.
