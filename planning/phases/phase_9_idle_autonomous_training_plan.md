# Phase 9 Plan: Idle-Time Autonomous Training Loop & Resource Governor

## 1. Executive Objective
Implement the autonomous idle-state training loop that detects when the laptop is idle, healthy, and on AC power to trigger dataset curation and QLoRA training in the background, pausing instantly when user activity is detected.

---

## 2. Technical Architecture & State Governor
```text
                         IDLE DETECTOR
                               │
               ┌───────────────┴───────────────┐
               ▼                               ▼
       User Active / Gaming             System Idle (>= 20 mins)
               │                               │
            STANDBY                            ▼
                                   RESOURCE POLICY CHECK
                           ├── AC Power Connected == True
                           ├── Battery > 50%
                           ├── GPU Temp < 78°C
                           └── Available RAM >= 4 GB
                                               │
                                 ┌─────────────┴─────────────┐
                                 ▼                           ▼
                             FAIL                       PASS
                                 │                           │
                              ABORT                          ▼
                                                    FREEZE CHAMPION MODEL
                                                             │
                                                             ▼
                                                    RUN DATASET CURATION
                                                             │
                                                             ▼
                                                    TRAIN QLoRA ADAPTER
                                                             │
                                                             ▼
                                                    EVALUATE & BENCHMARK
```

---

## 3. Scope & Deliverables
1. **Idle Detector Subsystem (`src/nova/scheduler/idle_detector.py`):**
   * Windows API / input monitoring for user inactivity timer (default: 20 minutes).
2. **Hardware Resource Monitor (`src/nova/scheduler/resource_manager.py`):**
   * Real-time checks for AC power, battery percentage, GPU temperature via NVML/nvidia-smi, and free RAM.
3. **Autonomous Training Lifecycle (`src/nova/scheduler/training_scheduler.py`):**
   * Orchestrates the freeze $\rightarrow$ curate $\rightarrow$ train $\rightarrow$ benchmark loop.
4. **User Interruption Handler (`src/nova/scheduler/interrupt_handler.py`):**
   * Listens for incoming chat requests; immediately pauses background training, releases GPU memory, and restores chat responsiveness.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] System accurately enters idle state after simulated inactivity.
- [ ] Training automatically pauses/aborts if GPU temperature exceeds 78°C or AC power is unplugged.
- [ ] Incoming chat request immediately suspends training with zero freeze in chat response latency.
- [ ] 100% test coverage on idle detection logic, hardware threshold evaluations, and interrupt handling.
