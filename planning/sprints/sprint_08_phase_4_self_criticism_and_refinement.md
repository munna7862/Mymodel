# Sprint 08: Metacognition, Self-Criticism & Refinement

## Sprint Metadata
- **Phase:** Phase 4 (Autonomous Thought Engine)
- **Sprint Goal:** Audit thought candidates for unsupported assumptions, circular reasoning, weak evidence and simulation leakage.

## User Stories & Acceptance Criteria

### Story 8.1: Self-Critic Auditor
Evaluate:
- assumptions;
- evidence strength;
- counterarguments;
- contradictions;
- circularity;
- simulation boundaries.

The critic may reduce confidence or reject a conclusion, but must not invent verification.

### Story 8.2: Structured Refinement
Pipeline:

```text
DRAFT → CRITIC → ALTERNATIVES → EVIDENCE CHECK → FINAL
```

Final records contain conclusions and evidence references, not hidden chain-of-thought.

## Dev Deliverables
- `src/nova/metacognition/self_critic.py`
- `src/nova/metacognition/refinement.py`
- `tests/unit/test_self_critic.py`

## Definition of Done
- [ ] Unsupported assumptions are detected.
- [ ] Circular reasoning fixtures are rejected/lowered.
- [ ] Simulation references require explicit simulation context.
- [ ] Refinement respects Phase 4 budgets.
- [ ] 100% green tests.
