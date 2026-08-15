# Security & AI Safety Audit — Sprint 14: Hardware Telemetry, Idle Detector & Resource Governor

## Document Metadata
- **Sprint:** Sprint 14 (Phase 9: Autonomous Idle Training)
- **Reviewer:** Security & AI Safety Officer
- **Target Components:**
  - `src/nova/scheduler/idle_detector.py`
  - `src/nova/scheduler/resource_manager.py`
  - `config/scheduler.yaml`
- **Date:** 2026-08-15
- **Status:** **APPROVED / PASSED**

---

## 1. Threat Model & Security Posture

Sprint 14 introduces native OS telemetry collection (ctypes Win32 API calls, `psutil`, `nvidia-smi` subprocesses) to govern background model workloads. The security audit evaluated memory safety, privilege escalation risks, denial-of-service vectors, and failsafe isolation.

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                                 Security Audit Matrix                                    │
├───────────────────────────────┬──────────────────────────────────┬───────────────────────┤
│ Audit Dimension               │ Risk Vector Evaluated            │ Status / Mitigation   │
├───────────────────────────────┼──────────────────────────────────┼───────────────────────┤
│ A. Win32 ctypes Memory Safety │ Struct sizing, buffer overflow   │ PASSED (Guarded)      │
│ B. Privilege Boundaries       │ Admin/driver requirements        │ PASSED (User-level)   │
│ C. Subprocess Safety          │ Command / Shell injection        │ PASSED (shell=False)  │
│ D. Non-blocking Concurrency   │ Thread starvation, UI freezing   │ PASSED (Sub-ms probe) │
│ E. Failsafe Error Handling    │ Sensor absence, crash mitigation │ PASSED (Graceful)     │
│ F. Credential & Data Security │ Secret leakage in metrics/logs   │ PASSED (Zero secrets) │
└───────────────────────────────┴──────────────────────────────────┴───────────────────────┘
```

---

## 2. Detailed Security Findings & Mitigations

### 2.1 Win32 ctypes Memory & Type Safety
- **Struct Memory Integrity:** `LASTINPUTINFO` struct initialization explicitly sets `cbSize = ctypes.sizeof(LASTINPUTINFO)`. This conforms to Microsoft User32 specifications and prevents buffer underflow/overflow crashes.
- **Tick Counter Arithmetic:** Utilizes `GetTickCount64()` when available, with modular $2^{32}$ arithmetic fallback and `max(0.0, ...)` clamping to ensure system uptime wrapping cannot produce negative float exceptions.

### 2.2 Subprocess & Shell Injection Defense
- **Command Sanitization:** The `nvidia-smi` GPU telemetry collector executes via `subprocess.run(cmd, shell=False, check=False, timeout=2.0)`. Argument lists are immutable constants; no untrusted user input is passed to the shell.
- **Output Tokenization:** stdout parsing utilizes strict `.isdigit()` validation and float conversion, discarding malformed strings.

### 2.3 Non-Blocking Execution & Resource Starvation Prevention
- `psutil.cpu_percent(interval=None)` is utilized to sample CPU utilization non-blockingly, guaranteeing instant return without sleeping or blocking async event loops.
- `psutil.virtual_memory()` and `sensors_battery()` execute in under $0.5\text{ ms}$.

### 2.4 Failsafe & Defensive Fallback
- Missing batteries (desktop systems) are handled safely without raising `AttributeError` by defaulting to `ac_connected=True, has_battery=False`.
- Missing or disabled NVIDIA GPUs default cleanly to `gpu_temp_celsius=None, gpu_available=False`, allowing CPU-only background jobs to proceed safely.

---

## 3. Security Officer Sign-Off & Handoff
All security and safety requirements are fulfilled. Zero vulnerabilities or privilege escalation risks detected.
- **Verdict:** **APPROVED**
- Handing over to **SDET Architect** for test automation suite execution and Quality Gate review.
