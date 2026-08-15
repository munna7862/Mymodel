# Phase 9 Plan: Idle-Time Autonomous Training Loop & Resource Governor

## 1. Executive Objective

Run autonomous thought, dataset curation and QLoRA training during periods when the laptop is genuinely idle, while immediately prioritizing interactive use.

## 2. State Machine

```text
ACTIVE
  ↓
IDLE_PENDING
  ↓
RESOURCE_CHECK
  ├── FAIL → STANDBY
  └── PASS
       ↓
BACKGROUND_WORK
       ↓
CHECKPOINT
       ↓
USER_ACTIVITY?
  ├── YES → PAUSE/CANCEL → ACTIVE
  └── NO
       ↓
EVALUATE
       ↓
NEXT JOB
```

## 3. Resource Policy

Initial defaults:

```text
idle duration: 20 minutes
AC required: true
battery minimum: 50%
GPU temperature soft limit: 78 C
minimum free RAM: 4 GB
```

These are policy defaults, not guaranteed hardware-safe values.

Add hysteresis:

```text
pause threshold
resume threshold
```

to avoid rapid start/stop oscillation.

## 4. Job Priority

```text
1. User interaction
2. API/tool work
3. Memory consolidation
4. Thought experiments
5. Dreams
6. Dataset curation
7. Training
```

## 5. Training Interruption

Do not promise literal zero-latency interruption.

Implement:

```text
user activity
  ↓
request cancellation
  ↓
checkpoint/abort at safe boundary
  ↓
release CUDA memory
  ↓
restore inference capacity
```

Use short training steps/checkpoint intervals to reduce interruption time.

## 6. Champion Handling

The champion is not physically "frozen" by modifying it.

Instead:

```text
champion = immutable reference
candidate = isolated training output
```

The active inference model remains unchanged until Phase 10 promotion.

## 7. Sprint 14A

- Windows idle detector;
- power state;
- GPU/RAM telemetry;
- state machine.

## 8. Sprint 14B

- scheduler;
- job priorities;
- cancellation;
- checkpoint/resume.

## 9. Sprint 15

- autonomous training integration;
- recovery after crashes;
- resource hysteresis;
- long-run soak test.

## 10. Acceptance Gate

- [ ] Idle state transitions are deterministic.
- [ ] AC/power/resource policies work.
- [ ] Training pauses at safe checkpoint boundaries.
- [ ] User interaction gets priority.
- [ ] Training resumes after interruption.
- [ ] No candidate can replace champion here.
- [ ] Crash recovery does not corrupt the registry.
- [ ] 100% Phase 9 tests pass.
