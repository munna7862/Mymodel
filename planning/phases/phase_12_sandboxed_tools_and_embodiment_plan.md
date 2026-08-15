# Phase 12 Plan: Sandboxed OS Tooling & Future Embodiment Interfaces

## 1. Executive Objective
Equip NOVA with auditable, sandboxed OS automation tools (filesystem, shell, web search) governed by strict permission policies, along with hardware abstraction interfaces for future physical embodiment (vision, audio, sensors).

---

## 2. Technical Architecture & Security Policy Engine
```text
                            TOOL REQUEST
                                 │
                                 ▼
                     SECURITY POLICY ENGINE
  ├── Workspace Boundary Check (No access outside project root)
  ├── Command Allowlist / Blocklist (Blocks rm -rf, format, regedit)
  └── Human Confirmation Gate (Prompts user for destructive actions)
                                 │
                 ┌───────────────┴───────────────┐
                 ▼ (Allowed)                     ▼ (Disallowed)
         SANDBOX EXECUTION                   ACCESS DENIED
  ├── File read/write (workspace only)    ├── Log in Security Audit
  ├── Python script runner                └── Return error to Agent
  └── Web search API (DuckDuckGo / local)
                 │
                 ▼
         AUDIT LOG RECORD
```

---

## 3. Scope & Deliverables
1. **Tool Registry & Schemas (`src/nova/tools/registry.py`):**
   * Pydantic schemas, parameter validation, and execution timeouts.
2. **Sandboxed Filesystem & Shell (`src/nova/tools/filesystem.py`, `src/nova/tools/shell.py`):**
   * Workspace-scoped path resolution; shell runner with timeout and stdout truncation.
3. **Security Policy Engine (`src/nova/tools/policy.py`):**
   * Enforces tool permissions, blocks dangerous system calls, and maintains audit trail (`data/security/tool_audit.log`).
4. **Future Embodiment Stubs (`src/nova/embodiment/`):**
   * Abstract interfaces for vision (camera frame analysis), audio (local STT/TTS), and sensor telemetry.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] Tool attempts to read/write outside workspace directory are blocked with a security exception.
- [ ] Dangerous OS commands (e.g. system file deletion, registry modification) are rejected.
- [ ] Valid workspace tools (file read/write, calculator, search) execute reliably within timeouts.
- [ ] Full pytest coverage for tool execution, security policy barriers, and audit logging.
