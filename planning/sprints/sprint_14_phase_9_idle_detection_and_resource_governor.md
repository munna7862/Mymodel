# Sprint 14: Hardware Telemetry & Idle Detector

## Sprint Metadata
* **Phase:** Phase 9 (Autonomous Idle Training)
* **Sprint Goal:** Implement the user inactivity detector and hardware safety governor (AC power, battery %, GPU temp < 78°C, available RAM).

---

## User Stories & Acceptance Criteria

### Story 14.1: User Inactivity Detector
* **As a** Scheduler,
* **I want to** monitor system activity and detect when the user has been inactive for $\ge 20\text{ minutes}$,
* **So that** autonomous background operations trigger only during idle periods.
* **Acceptance Criteria:**
  1. Detects mouse/keyboard idle duration on Windows via `win32api` / ctypes.
  2. Idle threshold configurable in `config/scheduler.yaml`.

### Story 14.2: Hardware Resource & Thermal Governor
* **As a** Safety Governor,
* **I want to** verify hardware conditions before granting permission for heavy training tasks,
* **So that** battery drainage, GPU overheating, or memory starvation are completely avoided.
* **Acceptance Criteria:**
  1. Checks AC power status (must be plugged in).
  2. Checks battery percentage ($\ge 50\%$).
  3. Checks GPU temperature via NVML / nvidia-smi (must be $< 78^\circ\text{C}$).
  4. Checks available system RAM ($\ge 4\text{ GB}$).

---

## Dev Deliverables & File Changes
* `src/nova/scheduler/idle_detector.py`: Windows user idle monitor.
* `src/nova/scheduler/resource_manager.py`: Hardware & thermal safety validator.
* `tests/unit/test_idle_governor.py`: Mocked telemetry and threshold enforcement tests.

---

## Definition of Done (DoD)
- [ ] Inactivity detected accurately.
- [ ] Safety checks block training if thermals exceed limits or AC is unplugged.
- [ ] 100% test pass rate.
