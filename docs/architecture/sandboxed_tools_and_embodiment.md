# Architecture Design — Sandboxed Tools & Embodiment Interfaces

## 1. Executive Summary
Sprint 19 introduces a capability-based security architecture for tool execution alongside decoupled embodiment interfaces. The design operates under a zero-trust model: no tool is granted permission implicitly.

```mermaid
flowchart TD
    A[Agent / LLM Subsystem] -->|Tool Execution Request| B[Tool Registry]
    B -->|Pre-Execution Inspection| C[Tool Policy Engine]
    C -->|Check Capability| D{Granted?}
    D -- No --> E[DENIED: Raise PermissionDeniedError]
    D -- Yes --> F{Check Blocklist?}
    F -- Blocked Pattern --> G[BLOCKED: Raise CommandBlockedError]
    F -- Clean --> H[Dispatch Sandboxed Tool]
    
    H --> I1[Sandboxed Filesystem Tool]
    H --> I2[Sandboxed Shell Tool]
    H --> I3[Sandboxed Web/Network Tool]
    H --> I4[Embodiment Simulation Interface]

    I1 --> J[Canonical Path & Boundary Check]
    I2 --> K[Binary Whitelist & Env Sanitization]
    I3 --> L[Domain Whitelist & Protocol Check]
    I4 --> M[Dry-Run Simulation Guard]

    J --> N[Immutable Audit Logger]
    K --> N
    L --> N
    M --> N
    E --> N
    G --> N
    N --> O[(data/security/tool_audit.log)]
```

---

## 2. Core Security Pillars

### A. Default-Deny Capability Matrix
Each tool declares required capabilities (e.g. `workspace.read`, `workspace.write`, `workspace.execute_python`, `network.search`, `network.http`). If the caller lacks any required capability, execution is aborted before touching OS or subprocess layers.

### B. Filesystem Sandboxing & Traversal Defense
Paths are canonicalized and checked using `relative_to(workspace_root)` for both logical paths and real paths (resolving symlinks/NTFS junctions). Traversal attempts (`../`) and out-of-workspace symlinks are strictly rejected.

### C. Shell Process Isolation & Whitelisting
Subprocesses are spawned with `shell=False`, argument lists, sanitized environment variables (stripping credentials), strict execution timeouts, and output truncation buffers.

### D. Network Separation
`network.search` and `network.http` are strictly decoupled. Arbitrary HTTP requests are subjected to private IP blocking (preventing cloud metadata exfiltration at `169.254.169.254`) and domain whitelist policies.

### E. Embodiment Abstraction & Simulation Gate
Multimodal perception and action interfaces (`VisionProvider`, `AudioProvider`, `SensorProvider`, `ActuatorProvider`) are modularly isolated. Physical actuation is hardlocked (`PhysicalActuationDisabledError`), guaranteeing zero physical side effects in this development phase.
