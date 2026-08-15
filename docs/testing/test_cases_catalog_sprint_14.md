# Pre-Development Test Cases Catalog — Sprint 14: Hardware Telemetry, Idle Detector & Resource Governor

## Document Metadata
- **Sprint:** Sprint 14 (Phase 9: Autonomous Idle Training)
- **Author:** SDET Architect
- **Target Subsystem:** `src/nova/scheduler/` (`idle_detector.py`, `resource_manager.py`, `config/scheduler.yaml`)
- **Date:** 2026-08-15
- **Status:** APPROVED & READY FOR DEV IMPLEMENTATION

---

## 1. Test Automation Strategy & Quality Objectives

Sprint 14 introduces the hardware telemetry, user inactivity detector, and resource governor components for Nova's Phase 9 autonomous background execution. To ensure high stability and non-flakiness on local developer workstations and Windows OS hardware, the testing strategy adheres to the following principles:

1. **Deterministic Mock Probes:** Real Windows API calls (`GetLastInputInfo`) and system telemetry (`psutil`, `pynvml`) are encapsulated behind injected probe interfaces to permit 100% deterministic time simulation and hardware state injection without flaky sleeps.
2. **State Machine Verification:** Exhaustively test state transitions across `ACTIVE`, `IDLE_PENDING`, `READY`, and `BLOCKED` states under all combinations of user activity and resource constraints.
3. **Hysteresis Anti-Oscillation Coverage:** Verify that resource fluctuations near critical boundaries (e.g., thermal thresholds fluctuating around 78°C) do not cause rapid start/stop thrashing.
4. **User Primacy Verification:** Validate that any user activity instantly preempts or blocks background tasks regardless of favorable hardware conditions.

---

## 2. Test Catalog Matrix

### Category A: User Inactivity Detector & State Machine (`IdleDetector`)

| Test ID | Scenario | Input / State Injection | Expected Output / State | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-IDLE-01` | Default Configuration Validation | Load `config/scheduler.yaml` | Idle threshold = 1200s (20m), pending threshold = 60s, poll interval = 5s | Unit |
| `TC-IDLE-02` | User Active State (Zero/Low Inactivity) | Inactivity = 5s (< pending threshold 60s) | State = `ACTIVE`, `is_idle()` = `False`, `idle_seconds` = 5.0 | Unit |
| `TC-IDLE-03` | Idle Pending Transition | Inactivity = 300s (>= pending threshold 60s, < idle threshold 1200s) | State = `IDLE_PENDING`, `is_idle()` = `False`, `idle_seconds` = 300.0 | Unit |
| `TC-IDLE-04` | Idle Confirmed Transition | Inactivity = 1250s (>= idle threshold 1200s) | State = `IDLE_CONFIRMED` (READY for governor), `is_idle()` = `True` | Unit |
| `TC-IDLE-05` | Immediate User Preemption Reset | State = `IDLE_CONFIRMED`, new input occurs -> Inactivity = 0s | Immediate transition to `ACTIVE`, `is_idle()` = `False` | Unit |
| `TC-IDLE-06` | Windows `LASTINPUTINFO` Ctypes Probe | Native platform probe on Windows / mock platform | Accurately computes `(GetTickCount - dwTime) / 1000.0` with millisecond precision | Unit |
| `TC-IDLE-07` | Tick Count Overflow / Clock Skew Protection | `GetTickCount` rollover or negative delta | Graceful clamping to 0.0s, log warning, prevent negative inactivity | Unit / Boundary |
| `TC-IDLE-08` | Custom Threshold Injection | Configured with custom threshold `idle_seconds = 300s` | Transition to `IDLE_CONFIRMED` occurs at 300s | Unit |

---

### Category B: Hardware Telemetry Collection (`HardwareTelemetryCollector`)

| Test ID | Scenario | Input / State Injection | Expected Output / Telemetry | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-TELEM-01` | System RAM Telemetry Collection | Mock `psutil.virtual_memory` (total=16GB, available=8GB) | `free_ram_gb` = 8.0, `total_ram_gb` = 16.0, `ram_percent` = 50.0 | Unit |
| `TC-TELEM-02` | AC Power & Battery Telemetry (AC Connected) | Mock `psutil.sensors_battery` (power_plugged=True, percent=95.0) | `ac_connected` = `True`, `battery_percent` = 95.0, `has_battery` = `True` | Unit |
| `TC-TELEM-03` | AC Power Disconnected (On Battery) | Mock `psutil.sensors_battery` (power_plugged=False, percent=60.0) | `ac_connected` = `False`, `battery_percent` = 60.0 | Unit |
| `TC-TELEM-04` | Desktop System Without Battery | Mock `psutil.sensors_battery` returning `None` | `ac_connected` = `True`, `battery_percent` = 100.0, `has_battery` = `False` | Unit / Edge |
| `TC-TELEM-05` | GPU Thermal Telemetry (NVML / SMI available) | Mock NVML returning temp = 65°C, VRAM used = 2048MB / 6144MB | `gpu_temp_celsius` = 65.0, `gpu_vram_free_gb` = 4.0 | Unit |
| `TC-TELEM-06` | GPU Unavailable / CPU-Only Fallback | NVML raises error or no NVIDIA GPU found | `gpu_temp_celsius` = `None`, `gpu_available` = `False`, graceful fallback | Unit / Edge |
| `TC-TELEM-07` | Non-Blocking Telemetry Polling | Rapid sequential polls | Zero blocking delay, cache ttl or instant read | Performance |

---

### Category C: Resource Policy & Hysteresis Evaluation (`ResourceGovernor`)

| Test ID | Scenario | Injected Conditions | Expected Governor Decision | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-GOV-01` | All Green Conditions (Eligible to Run) | Idle = 1300s, AC = True, Battery = 85%, GPU Temp = 62°C, Free RAM = 6GB | `state` = `READY`, `is_eligible` = `True`, `reasons` = `[]` | Unit |
| `TC-GOV-02` | User Active Priority Preemption | Idle = 10s (< 1200s), all hardware green | `state` = `ACTIVE`, `is_eligible` = `False`, `reasons` = `["USER_ACTIVE"]` | Unit |
| `TC-GOV-03` | Idle Pending (Not yet confirmed) | Idle = 500s (< 1200s), all hardware green | `state` = `IDLE_PENDING`, `is_eligible` = `False`, `reasons` = `["IDLE_PENDING"]` | Unit |
| `TC-GOV-04` | AC Power Disconnected Failure | Idle = 1300s, AC = False, Battery = 80%, other metrics green | `state` = `BLOCKED`, `is_eligible` = `False`, `reasons` contains `"AC_POWER_DISCONNECTED"` | Unit |
| `TC-GOV-05` | Battery Below Minimum Floor | Idle = 1300s, AC = True, Battery = 42% (< 50% start threshold) | `state` = `BLOCKED`, `is_eligible` = `False`, `reasons` contains `"BATTERY_BELOW_MINIMUM"` | Unit |
| `TC-GOV-06` | GPU Thermal Exceeded | Idle = 1300s, AC = True, Battery = 90%, GPU Temp = 81°C (> 78°C limit) | `state` = `BLOCKED`, `is_eligible` = `False`, `reasons` contains `"GPU_TEMPERATURE_EXCEEDED"` | Unit |
| `TC-GOV-07` | Free RAM Insufficient | Idle = 1300s, AC = True, Battery = 90%, GPU Temp = 60°C, Free RAM = 2.5GB (< 4GB) | `state` = `BLOCKED`, `is_eligible` = `False`, `reasons` contains `"INSUFFICIENT_FREE_RAM"` | Unit |
| `TC-GOV-08` | Multiple Simultaneous Blocked Reasons | Idle = 10s, AC = False, Battery = 30%, GPU Temp = 85°C, Free RAM = 1.5GB | `state` = `ACTIVE` (or `BLOCKED`), lists all applicable block reasons | Unit |
| `TC-GOV-09` | Thermal Hysteresis - Running Job Not Paused at 76°C | Job is RUNNING, GPU temp rises to 77°C (<= 78°C pause threshold) | `should_pause` = `False`, remains RUNNING | Unit |
| `TC-GOV-10` | Thermal Hysteresis - Pause at 79°C | Job is RUNNING, GPU temp exceeds 78°C (temp = 79°C) | `should_pause` = `True`, state transitions to `BLOCKED` | Unit |
| `TC-GOV-11` | Thermal Hysteresis - Resume Blocked at 76°C | Job is PAUSED/BLOCKED due to temp, temp drops to 76°C (> 73°C resume threshold) | `is_eligible` = `False`, `reasons` contains `"GPU_COOLING_DOWN_HYSTERESIS"` | Unit |
| `TC-GOV-12` | Thermal Hysteresis - Clean Resume at 72°C | Job is PAUSED/BLOCKED, temp drops to 72°C (<= 73°C resume threshold) | `state` = `READY`, `is_eligible` = `True` | Unit |
| `TC-GOV-13` | Battery Hysteresis | Running job pauses if battery < 45%, does not resume until battery >= 50% | `should_pause` and `is_eligible` respect 45%/50% hysteresis band | Unit |
| `TC-GOV-14` | RAM Hysteresis | Running job pauses if RAM < 3.5GB, does not resume until RAM >= 4.0GB | `should_pause` and `is_eligible` respect 3.5GB/4.0GB hysteresis band | Unit |

---

### Category D: End-to-End Orchestration & Pipeline Integration (`test_scheduler_governor_pipeline.py`)

| Test ID | Scenario | Description | Expected Output | Test Type |
| :--- | :--- | :--- | :--- | :--- |
| `TC-INT-01` | Full Lifecycle Simulation | Active user -> Idle pending -> Ready -> Job starts -> User returns -> Immediate Pause | State sequence: `ACTIVE` -> `IDLE_PENDING` -> `READY` -> `ACTIVE` | Integration |
| `TC-INT-02` | Flapping Thermal Waveform | Simulates oscillating temperature (74°C -> 79°C -> 76°C -> 71°C) | Governor pauses once at 79°C, stays paused at 76°C, resumes cleanly at 71°C (0 thrashing) | Integration |
| `TC-INT-03` | Configuration File Loading & Validation | Loads real `config/scheduler.yaml` with Pydantic validation | Validates all thresholds, default values, and type safety | Integration |
| `TC-INT-04` | Continuous Evaluation Callback / Poller | Governor evaluated on scheduled interval | Triggers on_state_change callbacks accurately with structured `ResourceDecision` | Integration |

---

## 3. SDET Sign-Off & Handoff
This Test Cases Catalog is verified and covers 100% of User Stories 14.1, 14.2, and 14.3.
- Handing over to **Dev Architect / Senior SDE** for production implementation.
