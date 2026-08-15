# Sprint 14: Hardware Telemetry, Idle Detector & Resource Governor

## Sprint Metadata
- **Phase:** Phase 9 (Autonomous Idle Training)
- **Sprint Goal:** Implement deterministic idle/resource state evaluation before any background job starts.

## User Stories & Acceptance Criteria

### Story 14.1: User Inactivity Detector
- Detect Windows mouse/keyboard inactivity.
- Default idle threshold: `20 minutes`.
- Configure threshold in `config/scheduler.yaml`.
- Expose a testable state machine.

### Story 14.2: Resource Policy
Initial defaults:
- AC required;
- battery minimum `50%`;
- GPU temperature soft limit `78°C`;
- free RAM minimum `4 GB`.

These are policy defaults, not claims of universal hardware safety.

Add hysteresis with distinct pause/resume thresholds to prevent start/stop oscillation.

### Story 14.3: Priority State
User interaction must outrank all background jobs.

Resource decision should return structured state:

```text
ACTIVE / IDLE_PENDING / READY / BLOCKED
```

with reasons for blocked conditions.

## Dev Deliverables
- `src/nova/scheduler/idle_detector.py`
- `src/nova/scheduler/resource_manager.py`
- `config/scheduler.yaml`
- `tests/unit/test_idle_governor.py`

## Definition of Done
- [ ] Idle transitions are deterministic.
- [ ] AC/battery/thermal/RAM policy is tested.
- [ ] Hysteresis is tested.
- [ ] Block reasons are observable.
- [ ] User-active state prevents background training.
- [ ] 100% test pass rate.
