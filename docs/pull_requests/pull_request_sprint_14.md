# Pull Request: Sprint 14 — Hardware Telemetry, Idle Detector & Resource Governor (Phase 9)

## Branch: `feature/sprint-14-resource-governor` $\rightarrow$ `main`

### Summary of Changes
Sprint 14 delivers the deterministic User Inactivity Detector, Hardware Telemetry Engine, and Resource Governor with Hysteresis for Phase 9 autonomous background execution (`src/nova/scheduler/`):

1. **User Inactivity Detector & State Machine (`idle_detector.py`)**:
   - Implements native Windows Win32 `GetLastInputInfo` telemetry via `ctypes` with cross-platform mock fallbacks and tick rollover protection.
   - Enforces a deterministic state machine transitioning across `ACTIVE`, `IDLE_PENDING`, and `IDLE_CONFIRMED`.
   - Supports configurable idle threshold (default: 20m / 1200s) and pending threshold (60s) via `config/scheduler.yaml`.
   - Guarantees immediate user-activity preemption (mouse/keyboard movement instantaneously restores state to `ACTIVE`).

2. **Multi-Source Hardware Telemetry Engine (`resource_manager.py`)**:
   - Collects system RAM (`psutil.virtual_memory`), AC line power status and battery percentage (`psutil.sensors_battery`), CPU utilization, and GPU thermals/VRAM (`nvidia-smi` / PyTorch CUDA).
   - Graceful fallback for desktop PCs (without battery sensors) and CPU-only / non-NVIDIA hardware.

3. **Resource Governor & Anti-Oscillation Hysteresis (`resource_manager.py`)**:
   - Evaluates hardware policies against configured safety boundaries: AC power required (`require_ac: true`), 50% battery minimum, 78°C GPU thermal soft-limit, and 4.0 GB free RAM minimum.
   - Implements separate resume/start versus pause thresholds to prevent thrashing/flapping under fluctuating hardware loads:
     - **GPU Thermals:** Pause at $> 78.0^\circ\text{C}$, Resume only at $\le 73.0^\circ\text{C}$ ($5^\circ\text{C}$ cooling hysteresis).
     - **Battery Floor:** Pause at $< 45.0\%$, Resume only at $\ge 50.0\%$ ($5\%$ charging hysteresis).
     - **System RAM:** Pause at $< 3.5\text{ GB}$, Resume only at $\ge 4.0\text{ GB}$ ($0.5\text{ GB}$ recovery buffer).
     - **GPU VRAM:** Pause at $< 0.8\text{ GB}$, Resume only at $\ge 1.5\text{ GB}$.
     - **CPU Utilization:** Pause at $> 85.0\%$, Resume only at $\le 75.0\%$.

4. **Structured Decision State Machine & Observer Callbacks (`resource_manager.py`)**:
   - Emits structured, typed `ResourceDecision` instances with state (`ACTIVE`, `IDLE_PENDING`, `READY`, `BLOCKED`), `is_eligible` boolean, `should_pause` boolean, observable `reasons` list, and full metrics snapshot.
   - Supports observer callbacks (`register_state_callback()`) for asynchronous event notifications.

5. **Configuration & Documentation**:
   - `config/scheduler.yaml`: Production-grade defaults and hysteresis configurations.
   - `docs/api/api_contracts_sprint_14.md`: Schemas, enumerations, and API contracts.
   - `docs/architecture/resource_governor_and_idle_detection.md`: Architectural blueprints and Mermaid diagrams.
   - `docs/testing/test_cases_catalog_sprint_14.md` and `docs/testing/qa_review_sprint_14.md`: Comprehensive QA test reports.
   - `docs/security/security_audit_sprint_14.md`: Security & AI Safety audit sign-off.
   - `docs/product/po_acceptance_review_sprint_14.md`: Product Owner release authorization.

---

### Verification & Quality Gate
- **Sprint 14 Test Suite:** 24/24 passed cleanly (`tests/unit/test_idle_governor.py`, `tests/integration/test_scheduler_governor_pipeline.py`).
- **Full Project Regression Suite:** 310 passed, 0 failed, 7 skipped across all 317 collected test cases in 34.36s.
- **Security Audit:** Approved with zero vulnerabilities (`docs/security/security_audit_sprint_14.md`).
- **Product Owner Review:** Approved and authorized for release (`docs/product/po_acceptance_review_sprint_14.md`).

---

### Multi-Persona Sign-Off Matrix
- [x] **Scrum Master**: Sprint planning & task breakdown verified.
- [x] **SDET Architect**: Pre-dev test cases catalog & 100% green test suite.
- [x] **Dev Architect / Senior SDE**: Modular architecture & strict type safety.
- [x] **Security & AI Safety Officer**: Memory integrity & non-blocking telemetry sign-off.
- [x] **Product Owner**: User stories & acceptance criteria sign-off.
- [x] **DevOps Engineer**: Clean git commit history & PR artifact packaging.
