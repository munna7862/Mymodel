# API Contracts & Schemas — Sprint 14: Hardware Telemetry, Idle Detector & Resource Governor

## Document Metadata
- **Sprint:** Sprint 14 (Phase 9: Autonomous Idle Training)
- **Author:** Dev Architect & Senior SDE
- **Package:** `src/nova/scheduler/`
- **Date:** 2026-08-15
- **Status:** APPROVED & FROZEN

---

## 1. Module Overview

The `src/nova/scheduler` module provides deterministic user inactivity monitoring, multi-source hardware telemetry collection, and a priority-based resource governor with hysteresis for autonomous background tasks.

```
┌─────────────────────────┐     ┌───────────────────────────────┐
│ Windows / Mock Input    │     │ psutil / nvidia-smi Telemetry │
│ (ctypes LASTINPUTINFO)  │     │ (RAM, Battery, GPU, CPU)      │
└────────────┬────────────┘     └───────────────┬───────────────┘
             │                                  │
             ▼                                  ▼
┌─────────────────────────┐     ┌───────────────────────────────┐
│      IdleDetector       │     │  HardwareTelemetryCollector   │
│  (State Machine: ACTIVE,│     │    (HardwareSnapshot Schema)  │
│   IDLE_PENDING, IDLE)   │     │                               │
└────────────┬────────────┘     └───────────────┬───────────────┘
             │                                  │
             └─────────────────┬────────────────┘
                               ▼
                ┌───────────────────────────────┐
                │       ResourceGovernor        │
                │  (Hysteresis & Primacy Logic) │
                └──────────────┬────────────────┘
                               │
                               ▼
                ┌───────────────────────────────┐
                │       ResourceDecision        │
                │ (ACTIVE/PENDING/READY/BLOCKED)│
                └───────────────────────────────┘
```

---

## 2. Pydantic Schemas & Enumerations

### 2.1 Enumerations

#### `UserActivityState`
```python
class UserActivityState(str, Enum):
    ACTIVE = "ACTIVE"
    IDLE_PENDING = "IDLE_PENDING"
    IDLE_CONFIRMED = "IDLE_CONFIRMED"
```

#### `ResourceState`
```python
class ResourceState(str, Enum):
    ACTIVE = "ACTIVE"          # User actively using system
    IDLE_PENDING = "IDLE_PENDING"  # System inactivity pending confirmation
    READY = "READY"            # Confirmed idle & all hardware policies satisfied
    BLOCKED = "BLOCKED"        # System idle, but 1+ hardware policies violated
```

#### `BlockReason`
```python
class BlockReason(str, Enum):
    USER_ACTIVE = "USER_ACTIVE"
    IDLE_PENDING = "IDLE_PENDING"
    AC_POWER_DISCONNECTED = "AC_POWER_DISCONNECTED"
    BATTERY_BELOW_MINIMUM = "BATTERY_BELOW_MINIMUM"
    BATTERY_BELOW_PAUSE = "BATTERY_BELOW_PAUSE"
    BATTERY_CHARGING_HYSTERESIS = "BATTERY_CHARGING_HYSTERESIS"
    GPU_TEMPERATURE_EXCEEDED = "GPU_TEMPERATURE_EXCEEDED"
    GPU_COOLING_DOWN_HYSTERESIS = "GPU_COOLING_DOWN_HYSTERESIS"
    INSUFFICIENT_FREE_RAM = "INSUFFICIENT_FREE_RAM"
    RAM_RECOVERY_HYSTERESIS = "RAM_RECOVERY_HYSTERESIS"
    INSUFFICIENT_GPU_VRAM = "INSUFFICIENT_GPU_VRAM"
    VRAM_RECOVERY_HYSTERESIS = "VRAM_RECOVERY_HYSTERESIS"
    CPU_UTILIZATION_EXCEEDED = "CPU_UTILIZATION_EXCEEDED"
    HARDWARE_TELEMETRY_UNAVAILABLE = "HARDWARE_TELEMETRY_UNAVAILABLE"
```

---

### 2.2 Configuration Schemas

#### `IdleDetectorConfig`
```python
class IdleDetectorConfig(BaseModel):
    idle_threshold_seconds: float = Field(default=1200.0, ge=1.0)
    pending_threshold_seconds: float = Field(default=60.0, ge=0.0)
    poll_interval_seconds: float = Field(default=5.0, ge=0.1)
```

#### `ResourcePolicyConfig`
```python
class ResourcePolicyConfig(BaseModel):
    require_ac: bool = Field(default=True)
    battery_min_percent: float = Field(default=50.0, ge=0.0, le=100.0)
    battery_pause_percent: float = Field(default=45.0, ge=0.0, le=100.0)
    gpu_temp_max_celsius: float = Field(default=78.0, ge=30.0, le=110.0)
    gpu_temp_resume_celsius: float = Field(default=73.0, ge=20.0, le=105.0)
    free_ram_min_gb: float = Field(default=4.0, ge=0.5)
    free_ram_pause_gb: float = Field(default=3.5, ge=0.2)
    gpu_vram_min_free_gb: float = Field(default=1.5, ge=0.1)
    gpu_vram_pause_free_gb: float = Field(default=0.8, ge=0.05)
    cpu_max_percent: float = Field(default=85.0, ge=10.0, le=100.0)
    cpu_resume_percent: float = Field(default=75.0, ge=5.0, le=100.0)
    user_primacy_enabled: bool = Field(default=True)
    preempt_on_user_input: bool = Field(default=True)
```

---

### 2.3 Response Contracts

#### `ResourceDecision`
```json
{
  "state": "READY",
  "is_eligible": true,
  "should_pause": false,
  "reasons": [],
  "metrics": {
    "idle_seconds": 1350.2,
    "user_activity_state": "IDLE_CONFIRMED",
    "ac_connected": true,
    "has_battery": true,
    "battery_percent": 88.0,
    "gpu_available": true,
    "gpu_temp_celsius": 64.0,
    "gpu_vram_free_gb": 4.1,
    "free_ram_gb": 6.8,
    "cpu_percent": 12.5,
    "current_job_running": false
  },
  "timestamp": "2026-08-15T10:00:00+00:00"
}
```

When system is blocked (e.g. overheating while running):
```json
{
  "state": "BLOCKED",
  "is_eligible": false,
  "should_pause": true,
  "reasons": [
    "GPU_TEMPERATURE_EXCEEDED"
  ],
  "metrics": {
    "idle_seconds": 1400.0,
    "user_activity_state": "IDLE_CONFIRMED",
    "ac_connected": true,
    "has_battery": true,
    "battery_percent": 85.0,
    "gpu_available": true,
    "gpu_temp_celsius": 79.5,
    "gpu_vram_free_gb": 3.8,
    "free_ram_gb": 5.5,
    "cpu_percent": 45.0,
    "current_job_running": true
  },
  "timestamp": "2026-08-15T10:05:00+00:00"
}
```

---

## 3. Public Method Specifications

### `IdleDetector`
- `get_inactivity_seconds() -> float`: Returns elapsed inactivity in seconds.
- `evaluate_state(inactivity_seconds: Optional[float] = None) -> UserActivityState`: Evaluates and returns state.
- `is_idle() -> bool`: Returns `True` iff `state == IDLE_CONFIRMED`.
- `reset() -> None`: Resets internal state to `ACTIVE`.

### `ResourceGovernor`
- `from_yaml(config_path: Union[str, Path]) -> ResourceGovernor`: Factory from YAML config.
- `evaluate(current_job_running: bool = False) -> ResourceDecision`: Full priority and hysteresis evaluation.
- `is_ready_to_start() -> bool`: Convenience check for pre-flight task trigger.
- `should_pause_running_job() -> Tuple[bool, List[str]]`: Polling check during job execution.
- `register_state_callback(callback: Callable[[ResourceDecision], None]) -> None`: Register observer.
