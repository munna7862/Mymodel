# Phase 10 Plan: Model Evaluation, Promotion & Rollback Engine

## 1. Executive Objective

Create the gatekeeper for autonomous model evolution.

A candidate is promoted only when it beats the champion on a protected evaluation suite without unacceptable regressions.

## 2. Evaluation Layers

```text
Candidate
  ↓
Smoke tests
  ↓
Fixed benchmark
  ↓
Regression suite
  ↓
Safety/isolation tests
  ↓
Champion comparison
  ↓
Promotion decision
```

## 3. Evaluation Dimensions

- factuality/knowledge retention;
- reasoning;
- multi-turn coherence;
- memory behavior;
- personality consistency;
- simulation separation;
- tool/schema behavior;
- prompt injection resistance;
- latency/VRAM regression.

## 4. Protected Evaluation Data

The benchmark contains:

```text
public/dev fixtures
protected validation
protected regression
```

Protected sets must not enter autonomous training.

## 5. Scoring

Do not rely on one aggregate score.

Use:

```text
overall score
per-dimension score
hard-fail checks
regression thresholds
```

Initial policy:

```text
overall improvement target: +3%
maximum critical factual regression: 2%
```

These are configurable starting policies.

A hard failure always overrides aggregate improvement.

## 6. Promotion Strategy

Prefer a version pointer/registry switch over physically replacing directories.

```text
candidate
  ↓
validated
  ↓
registry status = PROMOTABLE
  ↓
canary/shadow inference
  ↓
PROMOTE
  ↓
champion pointer updated
```

Rollback changes the pointer back to the previous known-good version.

## 7. Sprint 16A

- benchmark schema;
- fixed test set;
- evaluator.

## 8. Sprint 16B

- candidate/champion comparison;
- regression policy;
- hardware performance checks.

## 9. Sprint 17

- registry;
- canary;
- promotion;
- rollback;
- corruption recovery tests.

## 10. Acceptance Gate

- [ ] Candidate regression is detected.
- [ ] Genuine improvement can be promoted.
- [ ] Hard failures block promotion.
- [ ] Promotion is recoverable.
- [ ] Rollback restores the previous champion.
- [ ] Registry history remains immutable.
- [ ] No protected test data enters training.
- [ ] 100% Phase 10 tests pass.
