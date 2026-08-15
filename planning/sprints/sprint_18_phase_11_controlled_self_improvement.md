# Sprint 18: Controlled Self-Improvement Engine

## Sprint Metadata
- **Phase:** Phase 11 (Controlled Self-Improvement)
- **Sprint Goal:** Generate measurable improvement candidates for prompts, retrieval configuration and selected helper code without silently modifying the live system.

## User Stories & Acceptance Criteria

### Story 18.1: Risk-Tiered Optimization
**Tier 1, potentially automatic:**
- retrieval weights;
- non-critical thresholds;
- prompt variants.

**Tier 2, approval required:**
- agent prompts;
- orchestration/helper code;
- broader configuration.

**Tier 3, never autonomous:**
- security policy;
- credential handling;
- protected benchmark;
- promotion policy;
- interruption/shutdown controls.

### Story 18.2: Controlled Proposal Pipeline

```text
bottleneck/error
 → proposal
 → immutable baseline
 → isolated candidate
 → tests
 → protected benchmark
 → diff + metrics
 → approval policy
 → apply
 → audit
```

### Story 18.3: Code Candidate Isolation
A scratch directory alone is not a security sandbox.

Candidate code must run in a stronger isolation boundary where feasible, and the live process must never import unapproved candidate code.

## Dev Deliverables
- `src/nova/metacognition/prompt_optimizer.py`
- `src/nova/metacognition/param_tuner.py`
- `src/nova/metacognition/code_sandbox.py`
- `src/nova/metacognition/diff_logger.py`
- `tests/unit/test_self_improvement.py`

## Definition of Done
- [ ] Retrieval optimization is evaluated against fixed fixtures.
- [ ] Candidate changes do not modify live files before approval.
- [ ] Protected benchmark is used.
- [ ] Broken candidates are rejected.
- [ ] Every proposal has a diff, metrics and provenance.
- [ ] Security-critical components cannot be modified autonomously.
- [ ] 100% test pass rate.
