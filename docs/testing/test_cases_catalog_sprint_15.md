# Pre-Development Test Cases Catalog — Sprint 15: Closed-Loop Idle Autonomous Training & User Interruption

## Document Metadata
- **Sprint:** Sprint 15 (Phase 9: Autonomous Idle Training)
- **Author:** SDET Architect
- **Target Subsystem:** `src/nova/scheduler/` (`training_scheduler.py`, `interrupt_handler.py`, `config/scheduler.yaml`)
- **Date:** 2026-08-15
- **Status:** APPROVED & READY FOR DEV IMPLEMENTATION

---

## 1. Test Automation Strategy & Quality Objectives

Sprint 15 introduces the closed-loop autonomous idle training orchestrator, cooperative user interruption handler, resource reclamation engine, interruption latency budget tracker, and crash recovery subsystem. To guarantee zero regressions, safeguard the champion model, and prevent GPU out-of-memory or thread deadlocks, the testing strategy adheres to the following principles:

1. **Deterministic Orchestration & Hermetic Mocking:** Mock time, GPU telemetry, datasets, and trainer steps to evaluate closed-loop training end-to-end without requiring hours of physical compute or cloud dependencies.
2. **Strict Champion Immutability Enforcement:** Programmatically verify that champion adapters and base weights are never touched, altered, or overwritten during training, interruption, or crash recovery.
3. **Safe Checkpoint Boundary Interception:** Test cooperative cancellation at step boundaries, verifying that training does not corrupt state mid-tensor-update and always persists a resumable checkpoint before halting.
4. **Hardware Resource Reclamation & Inference Primacy:** Verify that GPU VRAM and process resources are immediately released upon interruption, and that inference readiness flags are asserted.
5. **Deterministic Latency Budget Measurement:** Measure latency from user interrupt trigger to inference readiness, asserting compliance against configured latency budgets.
6. **Robust Crash Recovery:** Verify that crashes, partial writes, or missing checkpoints trigger safe state isolation, leaving the candidate registry uncorrupted and resuming valid checkpoints cleanly.

---

## 2. Test Catalog Matrix

### Category A: Autonomous Training Orchestration & Closed-Loop Lifecycle (`TrainingScheduler`)

| Test ID | Scenario | Input / Injected State | Expected Output / State | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-SCHED-01` | Full Idle Closed-Loop Training Flow | Governor = `READY`, candidate samples available, Quality Gate passes | Flow executes: `IDLE_EVALUATION` -> `CURATING` -> `VALIDATING` -> `TRAINING` -> `CHECKPOINTING` -> `COMPLETED`. Candidate registered in registry. | Unit / Integration |
| `TC-SCHED-02` | Champion Immutability Verification | Champion adapter `champion_v1` in registry | Champion metadata and file contents remain 100% identical and unmodified post-training run. | Unit / Security |
| `TC-SCHED-03` | Non-Promotion Guarantee | Training successfully completes | Candidate status is `TRAINED` / `READY_FOR_EVALUATION`; champion adapter remains active champion; zero promotion call made. | Unit |
| `TC-SCHED-04` | Insufficient Candidate Samples Handled | Collector has 0 samples (or below minimum threshold) | Orchestrator logs informational skip, transitions back to `IDLE_EVALUATION` without error. | Unit |
| `TC-SCHED-05` | Quality Gate Rejection Flow | Curated dataset fails quality gate scoring (< 0.70 score) | Orchestrator aborts training run, records rejection reason, cleans up temp files, returns to `IDLE_EVALUATION`. | Unit |
| `TC-SCHED-06` | Non-Idle Governor State Prevents Training | Governor returns `ACTIVE` or `BLOCKED` | Orchestrator does not start training cycle; remains in waiting/polling loop. | Unit |
| `TC-SCHED-07` | Candidate Unique Identifier Generation | Multiple successive runs | Each candidate receives an isolated, unique timestamped ID (`candidate_YYYYMMDD_HHMMSS`). | Unit |

---

### Category B: User Interruption & Cooperative Cancellation (`TrainingInterruptHandler`)

| Test ID | Scenario | Injected Conditions | Expected Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-INTR-01` | User Activity Signal Triggers Cancellation | User input detected during step 15/50 | `TrainingInterruptHandler` sets cancellation event; trainer detects token at step 16 boundary. | Unit |
| `TC-INTR-02` | Safe Step Boundary Checkpoint on Interruption | Interruption requested mid-epoch | Trainer completes current step, executes safe checkpoint save, and returns clean `PAUSED` / `INTERRUPTED` status. | Unit |
| `TC-INTR-03` | Hardware Resource Reclamation | Interruption triggered while holding VRAM | VRAM cache is emptied (`torch.cuda.empty_cache()`), model weights unloaded from VRAM, memory freed. | Unit |
| `TC-INTR-04` | Inference Readiness Restoration | Interruption completed | `is_inference_ready()` returns `True`, inference locks released, interactive channel cleared. | Unit |
| `TC-INTR-05` | Interruption Latency Budget Compliance | Checkpoint interval = 10 steps, interrupt triggered | Latency from interrupt request to inference readiness measured and asserted $\le$ configured budget (e.g. $\le 2000$ ms in mock / $\le 1$ step interval). | Unit / Perf |
| `TC-INTR-06` | Multiple / Concurrent Interrupt Signals | User types repeatedly during cancellation | Handler is idempotent, handles concurrent signals thread-safely without exception. | Unit / Concurrency |
| `TC-INTR-07` | Governor Resource Degradation Triggers Interruption | GPU temp spikes to 80°C (thermal pause) | Interrupt handler receives governor pause signal, stops training at safe boundary, marks status `PAUSED`. | Unit |

---

### Category C: Crash Recovery & Resumption Engine (`TrainingScheduler` Recovery)

| Test ID | Scenario | Injected State | Expected Recovery Behavior | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-REC-01` | Resume Training from Valid Checkpoint | Incomplete run with checkpoint at step 20/50 | Orchestrator detects checkpoint, resumes trainer from step 20, completes remaining 30 steps. | Unit / Integration |
| `TC-REC-02` | Scheduler Crash Recovery (Missing Checkpoint) | Process died before step 1 checkpoint saved | Orchestrator marks candidate as `FAILED_RECOVERABLE`, isolates temp dir, does not corrupt registry. | Unit / Negative |
| `TC-REC-03` | Corrupt Checkpoint Detection & Quarantine | Checkpoint file has checksum mismatch / corrupt JSON | Checkpoint validator rejects corrupt file, quarantines candidate run, safely aborts without crash. | Unit / Negative |
| `TC-REC-04` | Crash During Registry Write Safeguard | Mock error during candidate metadata write | Atomic write pattern ensures registry remains consistent; champion remains intact. | Unit / Negative |
| `TC-REC-05` | Clean Restart After Unexpected Process Halt | Restart scheduler with leftover lock files / temp dirs | Stale locks pruned safely, temporary training scratch cleaned, scheduler starts in clean `IDLE_EVALUATION` state. | Unit |

---

### Category D: End-to-End Autonomous Training Pipeline (`test_idle_training_loop.py`)

| Test ID | Scenario | Sequence of Events | Expected Result | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-E2E-01` | Complete Autonomous Idle Training Cycle | Idle confirmed -> Curate -> Gate -> Train -> Checkpoint -> Register | Full lifecycle executes hermetically; candidate adapter saved in registry; champion unmodified. | Integration |
| `TC-E2E-02` | User Interruption During Idle Training | Idle confirmed -> Training starts -> User types at step 25 -> Interrupt -> Resume when idle | Training halts safely at step 25, inference restored immediately, training resumes to step 50 when idle returns. | Integration |
| `TC-E2E-03` | Thermal Degradation -> Pause -> Cooldown -> Resume | Training starts -> Temp reaches 80°C -> Pauses at step 10 -> Cooldown to 70°C -> Resumes | Seamless pause/resume with 0 data loss and 0 registry corruption. | Integration |
| `TC-E2E-04` | Interruption Latency Budget End-to-End Verification | High-frequency telemetry check during interrupt | Interruption latency measured and logged in telemetry manifest; verified within SLA. | Integration |

---

## 3. SDET Sign-Off & Handoff
This Test Cases Catalog is verified and covers 100% of User Stories 15.1, 15.2, and 15.3.
- Handing over to **Dev Architect / Senior SDE** for production implementation.
