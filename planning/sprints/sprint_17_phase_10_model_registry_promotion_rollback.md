# Sprint 17: Champion Registry, Canary Promotion & Rollback

## Sprint Metadata
- **Phase:** Phase 10 (Model Evaluation & Rollback)
- **Sprint Goal:** Safely promote validated candidates through a versioned registry with recoverable rollback.

## User Stories & Acceptance Criteria

### Story 17.1: Comparative Promotion Policy
Initial configurable policy:
- overall improvement target: `>= +3%`;
- maximum critical factual regression: `< 2%`;
- simulation separation: hard requirement;
- safety/hard-fail checks: must pass.

A candidate may be rejected even with a higher overall score.

### Story 17.2: Versioned Registry
Record:
- candidate/base model ID and hash;
- adapter hash;
- dataset hash;
- benchmark hash/version;
- per-dimension metrics;
- promotion decision;
- previous champion;
- timestamps;
- rollback history.

Prefer a version pointer/registry state over replacing the champion directory in place.

### Story 17.3: Canary & Rollback
Promotion sequence:

```text
validated candidate
 → registry PROMOTABLE
 → optional local canary/shadow test
 → champion pointer update
 → health check
 → retain previous champion
```

On failure, restore the previous known-good pointer.

Avoid claiming zero downtime unless the actual serving architecture proves it.

## Dev Deliverables
- `src/nova/training/promotion.py`
- `src/nova/training/model_registry.py`
- `tests/integration/test_promotion_rollback.py`

## Definition of Done
- [ ] Candidate regression is rejected.
- [ ] Genuine improvement can be promoted.
- [ ] Hard safety failures block promotion.
- [ ] Promotion is recoverable.
- [ ] Rollback restores previous champion.
- [ ] Registry history is immutable/auditable.
- [ ] No candidate promotion occurs in Phase 9.
- [ ] 100% green test report.
