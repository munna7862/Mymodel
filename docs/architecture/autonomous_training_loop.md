# Architecture Design: Autonomous Idle Training Loop & Interruption Orchestrator

## Document Metadata
- **Sprint:** Sprint 15 (Phase 9: Autonomous Idle Training)
- **Author:** Dev Architect & Senior SDE
- **Target Modules:** `src/nova/scheduler/` & `src/nova/training/`
- **Date:** 2026-08-15
- **Status:** APPROVED & ARCHITECTURALLY SIGNED OFF

---

## 1. System Overview

Sprint 15 delivers the closed-loop autonomous training orchestrator that completes Phase 9. It coordinates candidate curation, quality evaluation, conservative 4-bit QLoRA fine-tuning, safe step-boundary checkpointing, resource reclamation, user interruption, and crash recovery.

```mermaid
stateDiagram-v2
    [*] --> IDLE_EVALUATION
    
    IDLE_EVALUATION --> CURATING: Governor READY (Idle Confirmed + Telemetry Green)
    IDLE_EVALUATION --> IDLE_EVALUATION: Blocked / Active / Telemetry Bad
    
    CURATING --> VALIDATING: Samples >= Min Threshold (>= 5)
    CURATING --> IDLE_EVALUATION: Insufficient Samples (< 5)
    
    VALIDATING --> TRAINING: Passed Quality Gate >= Threshold
    VALIDATING --> ABORTED: Low Quality Score / Violations
    
    TRAINING --> CHECKPOINTING: Step Interval / Final Step Reached
    TRAINING --> PAUSED: User Activity / Thermal Throttle (Interrupt Token)
    
    CHECKPOINTING --> TRAINING: Intermediate Step Saved
    CHECKPOINTING --> COMPLETED: Final Step 50 Saved & Registered
    
    PAUSED --> IDLE_EVALUATION: Resource Reclaimed & Resumable
    ABORTED --> IDLE_EVALUATION: Cleanup & Return to Pool
    COMPLETED --> [*]: Handed to Phase 10 (Candidate Registered)
```

---

## 2. Core Architectural Components

### 2.1 Autonomous Training Orchestrator (`TrainingScheduler`)
- **Closed-Loop Execution:** Integrates `ResourceGovernor`, `CandidateCollector`, `DatasetCurator`, `QualityGate`, `QLoRATrainer`, and `CandidateAdapterRegistry`.
- **Champion Immutability Firewall:** Champion adapter files in `models/champion/` are strictly read-only. The orchestrator generates distinct candidate runs (`candidate_YYYYMMDD_HHMMSS`) in `models/candidates/`.
- **Phase 10 Non-Promotion Guarantee:** When a training cycle concludes, the candidate is registered in the registry as `REGISTERED` with full lineage and validation metrics. It is never automatically promoted to champion.

### 2.2 Cooperative User Interruption & Resource Reclamation (`TrainingInterruptHandler`)
- **User Primacy:** On user activity (mouse/keyboard input or interactive chat request), the interrupt handler sets a cooperative cancellation token.
- **Safe Step Boundary:** The training loop polls the cancellation token after each gradient step, saving a complete and resumable checkpoint (`checkpoint-<step>`) without leaving half-written weights.
- **Resource Reclamation:** Upon stepping out, the handler triggers `torch.cuda.empty_cache()`, runs `gc.collect()`, and sets `_inference_ready_event = True`.
- **Interruption Latency Budget:** Measures duration from cancellation request to inference readiness, ensuring strict adherence to the configured SLA ($\le 2500$ ms).

### 2.3 Crash Recovery & Resumption Engine
- **Deterministic Checkpoint Resumption:** Detects incomplete candidate directories and resumes training from the highest verified checkpoint (`checkpoint-N`), syncing dataset offsets and maintaining loss history.
- **Corrupt Directory Quarantine:** Checks candidate folders for missing files (`adapter_config.json`, `trainer_state.json`, `adapter_model.bin`) and moves corrupted directories into a safe `quarantine/` folder rather than crashing or polluting the active registry.
- **Integrity Validation:** Verifies that champion models remain intact across all crash recovery and restart cycles.

---

## 3. Hardware & Concurrency Boundaries
- **Target Envelope:** Optimized for RTX 3050 Laptop / Desktop (6GB VRAM, 4-bit NF4, conservative batch size 1).
- **Thread Safety:** Cooperative cancellation utilizes lightweight `threading.Event()` and mutex locks, avoiding hard thread termination (`SIGKILL`) which could corrupt CUDA drivers or lock file descriptors.
