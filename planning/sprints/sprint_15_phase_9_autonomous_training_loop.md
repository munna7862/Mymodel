# Sprint 15: Closed-Loop Idle Autonomous Training & User Interruption

## Sprint Metadata
- **Phase:** Phase 9 (Autonomous Idle Training)
- **Sprint Goal:** Orchestrate idle background work while treating the champion as an immutable reference and giving interactive use priority.

## User Stories & Acceptance Criteria

### Story 15.1: Autonomous Training Orchestrator

```text
READY
 → curate
 → validate dataset
 → train candidate
 → checkpoint
 → hand off to Phase 10
```

The orchestrator must not promote the candidate.

Do not "freeze" the champion by modifying it. The champion remains an immutable registry/version reference while the candidate trains separately.

### Story 15.2: User Interruption
On user activity/chat request:
1. request training cancellation;
2. reach a safe checkpoint boundary;
3. persist resumable state where possible;
4. release training resources;
5. restore inference capacity.

Do not claim literal instantaneous pause. Define and measure an interruption latency budget based on checkpoint frequency and observed hardware.

### Story 15.3: Recovery
- resume interrupted training;
- recover from scheduler crash;
- avoid corrupting candidate registry;
- never alter champion.

## Dev Deliverables
- `src/nova/scheduler/training_scheduler.py`
- `src/nova/scheduler/interrupt_handler.py`
- `tests/integration/test_idle_training_loop.py`

## Definition of Done
- [ ] Closed-loop candidate training works under simulated idle conditions.
- [ ] User activity requests cancellation.
- [ ] Training stops at safe boundaries and resumes.
- [ ] Inference capacity is restored.
- [ ] Candidate is handed to Phase 10 without automatic promotion.
- [ ] Crash recovery is tested.
- [ ] 100% green test report.
