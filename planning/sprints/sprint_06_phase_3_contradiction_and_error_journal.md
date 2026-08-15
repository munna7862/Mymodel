# Sprint 06: Contradiction Engine & Error Journal

## Sprint Metadata
- **Phase:** Phase 3 (Learning & Verification)
- **Sprint Goal:** Detect knowledge conflicts and preserve an auditable record of errors and corrections.

## User Stories & Acceptance Criteria

### Story 6.1: Contradiction Detection
Compare new claims with related memories.

On conflict:
- preserve both versions;
- record evidence;
- choose `SUPERSEDED`, `CONTRADICTED` or unresolved status according to verification policy.

Do not use confidence alone as proof of truth.

### Story 6.2: Persistent Error Journal
Store:
- `id`
- question/context
- wrong answer
- corrected answer
- cause
- severity
- evidence
- prevention rule
- timestamps
- resolution status

Prevention rules are contextual guidance, not permanent truth.

## Dev Deliverables
- `src/nova/learning/contradiction.py`
- `src/nova/metacognition/error_journal.py`
- `tests/unit/test_error_journal.py`

## Definition of Done
- [ ] Contradictions preserve history.
- [ ] Corrections create journal entries.
- [ ] Root causes and evidence are recorded.
- [ ] Prevention rules can be tested without mutating verified memory.
- [ ] 100% green test report.
