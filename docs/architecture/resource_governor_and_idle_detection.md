# Architecture Design — Sprint 14: Hardware Telemetry, Idle Detector & Resource Governor

## Document Metadata
- **Sprint:** Sprint 14 (Phase 9: Autonomous Idle Training)
- **Author:** Dev Architect & Senior SDE
- **Subsystem:** Background Scheduler, Telemetry, and Resource Governance
- **Date:** 2026-08-15
- **Status:** APPROVED

---

## 1. Architectural Motivation & Guardrails

Phase 9 introduces autonomous background training for Nova. On user workstations (specifically targeted for local hardware such as Lenovo LOQ with NVIDIA RTX 3050 6GB Laptop GPU), unconstrained background execution presents severe risks:
1. **User Experience Degradation:** Background jobs competing for GPU/CPU/RAM during active user workloads introduce input latency, framerate drops, and UI freezing.
2. **Thermal Stress & Hardware Degradation:** Heavy 4-bit fine-tuning or quantization loops can rapidly elevate GPU temperatures beyond safe continuous thresholds.
3. **Battery Drain:** Running fine-tuning while disconnected from AC power exhausts laptop batteries in minutes.
4. **Flapping / Start-Stop Thrashing:** Without hysteresis, a fluctuating metric (such as GPU temperature cycling around 78°C) causes repetitive, damaging process pause/resume cycles.

To eliminate these risks, Sprint 14 engineers a layered, deterministic telemetry and resource governor system.

---

## 2. Component Architecture & Data Flow

```mermaid
flowchart TD
    subgraph Inputs["1. Telemetry Sources"]
        WIN_INPUT["Windows User32\nGetLastInputInfo"]
        PSUTIL_RAM["System RAM\npsutil.virtual_memory"]
        PSUTIL_PWR["Power & Battery\npsutil.sensors_battery"]
        NVML_GPU["GPU Thermals & VRAM\nPyTorch / nvidia-smi"]
    end

    subgraph Probes["2. Probe Layer"]
        IDLE_DET["IdleDetector\n(UserActivityState Machine)"]
        TELEM_COL["HardwareTelemetryCollector\n(HardwareSnapshot)"]
    end

    subgraph Governance["3. Resource Governor Engine"]
        GOV["ResourceGovernor"]
        POLICY["ResourcePolicyConfig\n(config/scheduler.yaml)"]
        HYST["Hysteresis Evaluator\n(Resume vs Pause Thresholds)"]
    end

    subgraph Decisions["4. Decision & Output State"]
        DECISION{"Structured State"}
        STATE_ACT["ACTIVE\n(User Active)"]
        STATE_PEND["IDLE_PENDING\n(Timer Counting)"]
        STATE_READY["READY\n(All Policies Green)"]
        STATE_BLOCK["BLOCKED\n(Policy Violated)"]
    end

    WIN_INPUT --> IDLE_DET
    PSUTIL_RAM --> TELEM_COL
    PSUTIL_PWR --> TELEM_COL
    NVML_GPU --> TELEM_COL

    IDLE_DET --> GOV
    TELEM_COL --> GOV
    POLICY --> GOV
    HYST --> GOV

    GOV --> DECISION
    DECISION --> STATE_ACT
    DECISION --> STATE_PEND
    DECISION --> STATE_READY
    DECISION --> STATE_BLOCK
```

---

## 3. Detailed Subsystem Specifications

### 3.1 User Inactivity State Machine (`IdleDetector`)
The idle detector tracks user input via Windows native `GetLastInputInfo`.
- **`ACTIVE`**: User has interacted within the last `pending_threshold_seconds` (default: 60s).
- **`IDLE_PENDING`**: Inactivity is between `pending_threshold_seconds` and `idle_threshold_seconds` (e.g., 60s to 1200s).
- **`IDLE_CONFIRMED`**: Inactivity $\ge 1200\text{s}$ (20 minutes). Background tasks may proceed to hardware evaluation.
- **User Primacy Preemption**: Any detected keyboard/mouse input instantaneously resets the state machine to `ACTIVE`, preempting background jobs.

```mermaid
stateDiagram-v2
    [*] --> ACTIVE
    ACTIVE --> IDLE_PENDING: Inactivity >= 60s
    IDLE_PENDING --> IDLE_CONFIRMED: Inactivity >= 1200s (20m)
    IDLE_PENDING --> ACTIVE: User Input (Inactivity = 0s)
    IDLE_CONFIRMED --> ACTIVE: User Input (Inactivity = 0s)
```

---

### 3.2 Hysteresis & Anti-Oscillation Model

To prevent rapid on/off oscillation around safety boundaries, separate thresholds govern **start/resume** versus **pause** decisions:

| Metric | Resume / Start Threshold (Entering READY) | Pause Threshold (Exiting to BLOCKED) | Hysteresis Delta |
| :--- | :--- | :--- | :--- |
| **GPU Temperature** | $\le 73.0^\circ\text{C}$ | $> 78.0^\circ\text{C}$ | $5.0^\circ\text{C}$ cooling band |
| **Battery Percentage** | $\ge 50.0\%$ | $< 45.0\%$ | $5.0\%$ charging band |
| **Free System RAM** | $\ge 4.0\text{ GB}$ | $< 3.5\text{ GB}$ | $0.5\text{ GB}$ buffer band |
| **Free GPU VRAM** | $\ge 1.5\text{ GB}$ | $< 0.8\text{ GB}$ | $0.7\text{ GB}$ buffer band |
| **CPU Utilization** | $\le 75.0\%$ | $> 85.0\%$ | $10.0\%$ headroom band |

When a background job is actively running (`current_job_running=True`), it continues executing safely until a **Pause Threshold** is crossed. Once paused, it cannot resume until hardware cools/recovers to the more conservative **Resume Threshold**.

---

## 4. Error Handling & Failsafe Guarantees
1. **Desktop / Non-Battery Systems**: When `psutil.sensors_battery()` returns `None`, the collector reports `ac_connected=True` and `has_battery=False`, ensuring desktop workstations are not erroneously blocked.
2. **GPU Missing / CPU-Only Systems**: If NVIDIA telemetry is unavailable, the governor gracefully skips GPU thermal/VRAM checks without crashing or halting non-GPU background jobs.
3. **Tick Rollover Protection**: Windows tick count differences are normalized to prevent negative inactivity durations during system uptime wrapping.
