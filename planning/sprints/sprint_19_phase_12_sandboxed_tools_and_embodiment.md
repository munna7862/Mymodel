# Sprint 19: Sandboxed OS Tooling & Embodiment Interfaces

## Sprint Metadata
* **Phase:** Phase 12 (Sandboxed Tools & Embodiment)
* **Sprint Goal:** Equip NOVA with sandboxed OS tools (filesystem, shell, web search) with strict permission policies, security audit logging, and hardware embodiment stubs.

---

## User Stories & Acceptance Criteria

### Story 19.1: Sandboxed OS Tool Registry
* **As an** Agent Core,
* **I want to** invoke explicit tools (read file, write file, execute script, search web) with schema validation and timeouts,
* **So that** I can perform real tasks safely on the local system.
* **Acceptance Criteria:**
  1. File operations restricted to project workspace directory.
  2. Shell execution blocks dangerous system commands (`format`, `regedit`, `rm -rf /`).
  3. Execution logs recorded in `data/security/tool_audit.log`.

### Story 19.2: Future Embodiment Interfaces
* **As a** Robotics Architect,
* **I want to** establish abstract interfaces for vision (camera frame processing), audio (local TTS/STT), and sensor telemetry,
* **So that** NOVA can readily integrate with physical hardware in future expansions.
* **Acceptance Criteria:**
  1. Base interfaces defined in `src/nova/embodiment/`.
  2. Unit tests verify mock sensor data processing.

---

## Dev Deliverables & File Changes
* `src/nova/tools/registry.py`: Pydantic tool registry.
* `src/nova/tools/filesystem.py`, `shell.py`, `web.py`: Sandboxed tool implementations.
* `src/nova/tools/policy.py`: Security policy engine & audit logger.
* `src/nova/embodiment/interfaces.py`: Embodiment base classes.
* `tests/unit/test_sandboxed_tools.py`: Tool execution and security boundary tests.

---

## Definition of Done (DoD)
- [ ] Sandboxed tools execute safely within workspace boundaries.
- [ ] Security policy blocks unauthorized operations and logs events.
- [ ] 100% green test report.
