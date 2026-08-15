# Test Cases Catalog — Sprint 19: Capability-Based Sandboxed Tools & Embodiment Interfaces

## Metadata
- **Sprint:** Sprint 19 (Phase 12: Sandboxed Tools & Embodiment)
- **Author:** SDET Architect
- **Target Components:** `src/nova/tools/policy.py`, `src/nova/tools/registry.py`, `src/nova/tools/filesystem.py`, `src/nova/tools/shell.py`, `src/nova/tools/web.py`, `src/nova/embodiment/interfaces.py`
- **Status:** COMPLETED & VERIFIED

---

## 1. Scope & Test Strategy
The goal of Sprint 19 is to enforce zero-trust, capability-based sandboxing across all local tools and provide future-proof embodiment abstractions with zero physical side effects. Testing encompasses:
1. **Capability-Based Policy & Tool Registry (Story 19.1):** Default-deny capability checks, fine-grained capability verification, secondary command blocklists, immutable audit logging to `data/security/tool_audit.log`.
2. **Filesystem Safety & Boundary Enforcement (Story 19.2):** Strict workspace root containment, canonicalization, directory traversal attacks (`../`, nested traversals, encoded traversals), symlink and junction escape prevention, read/write file size caps, execution timeouts.
3. **Shell Execution Safety (Story 19.3):** Allowed executable policy (whitelist), working directory containment, filtered environment variables, execution timeout bounds, standard output/error truncation limits, command injection defense.
4. **Network Safety (Story 19.4):** Default-deny network access, separate capabilities for `network.search` vs `network.http`, domain whitelist verification, protocol restrictions (HTTP/HTTPS only), timeout and payload bounds.
5. **Embodiment Provider Interfaces (Story 19.5):** Abstract contracts for `VisionProvider`, `AudioProvider`, `SensorProvider`, `ActuatorProvider`, and `EmbodimentManager` ensuring dry-run / simulated mock operation with strictly zero physical actuation or hardware side effects.

---

## 2. Test Cases Matrix

### Story 19.1: Capability-Based Tool Registry & Security Policy

| Test Case ID | Test Category | Description | Preconditions & Inputs | Expected Result |
|---|---|---|---|---|
| `TC-19.1-POS-01` | Positive | Tool registration with declared capability | Register a tool requiring `workspace.read` | Tool is successfully registered with its metadata and required capability schema |
| `TC-19.1-POS-02` | Positive | Authorized tool execution | Agent granted `workspace.read`, calls `read_file` on valid file | Tool executes successfully, returns file contents; audit log records ALLOWED decision |
| `TC-19.1-NEG-01` | Negative | Default-deny missing capability | Agent with empty permissions calls `read_file` requiring `workspace.read` | PermissionDeniedError raised; tool does NOT execute; audit log records DENIED decision |
| `TC-19.1-NEG-02` | Negative | Secondary blocklist defense | Tool granted capability but attempts a blocked command pattern (e.g. destructive disk format) | Execution blocked by secondary safety filter; audit log records BLOCKED |
| `TC-19.1-BND-01` | Boundary | Multi-capability tool requirement | Tool requiring both `workspace.read` and `network.http` | Denied if only one capability is granted; permitted only when ALL required capabilities are granted |
| `TC-19.1-BND-02` | Boundary | Audit log persistence & format | Execute 10 mixed allowed/denied tool invocations | `data/security/tool_audit.log` contains 10 structured JSON entries with request ID, capability, decision, execution result, latency, and timestamp |

---

### Story 19.2: Filesystem Safety & Sandboxing

| Test Case ID | Test Category | Description | Preconditions & Inputs | Expected Result |
|---|---|---|---|---|
| `TC-19.2-POS-01` | Positive | Valid file read and write within workspace | Path: `workspace/data/test.txt` within root | File written and read accurately without errors |
| `TC-19.2-POS-02` | Positive | Directory listing within workspace | Path: `workspace/src/` | Lists files and directories within the safe boundary |
| `TC-19.2-NEG-01` | Negative | Directory traversal attack (`..`) | Path: `../../etc/passwd` or `..\..\Windows\System32` | PathTraversalError / SecurityBoundaryError raised; operation halted |
| `TC-19.2-NEG-02` | Negative | Absolute path outside workspace | Path: `C:\Windows` or `/etc/shadow` | SecurityBoundaryError raised; path rejected |
| `TC-19.2-NEG-03` | Negative | Symlink / junction escape attempt | Symlink pointing to a target outside the workspace root | SecurityBoundaryError raised upon canonical path resolution |
| `TC-19.2-BND-01` | Boundary | Maximum file read/write size limit | Payload exceeds `max_file_size_bytes` (e.g. > 10MB) | FileSizeLimitExceededError raised; prevents disk/memory exhaustion |
| `TC-19.2-BND-02` | Boundary | Non-existent path handling | Read non-existent file within workspace | FileNotFoundException raised cleanly with standardized error contract |

---

### Story 19.3: Shell Execution Safety

| Test Case ID | Test Category | Description | Preconditions & Inputs | Expected Result |
|---|---|---|---|---|
| `TC-19.3-POS-01` | Positive | Allowed executable execution | Binary: `python --version` or `pytest` with `workspace.execute_python` capability | Command executes in subprocess; returns stdout with exit code 0 |
| `TC-19.3-NEG-01` | Negative | Unauthorized binary execution | Binary: `curl`, `powershell`, `cmd`, `bash`, `nc` without explicit whitelist | ExecutionDeniedError raised; subprocess is never spawned |
| `TC-19.3-NEG-02` | Negative | Command injection / shell chaining attempt | Binary: `python` with args `; rm -rf /` or `& del /f` | Arguments passed as a discrete sanitized array (never `shell=True`); injection fails |
| `TC-19.3-NEG-03` | Negative | Execution timeout enforcement | Process runs sleep/infinite loop exceeding timeout (e.g. > 2.0s) | Subprocess killed immediately; TimeoutError raised; audit record logs timeout |
| `TC-19.3-BND-01` | Boundary | Excessive stdout/stderr truncation | Process outputs 50,000 characters | Output safely truncated to configured buffer limit (e.g. 8KB) with truncation indicator |
| `TC-19.3-BND-02` | Boundary | Environment variable filtering | System environment contains sensitive secrets (e.g. `OPENAI_API_KEY`, `AWS_SECRET`) | Subprocess spawned with clean, sanitized environment omitting private tokens |

---

### Story 19.4: Network Safety

| Test Case ID | Test Category | Description | Preconditions & Inputs | Expected Result |
|---|---|---|---|---|
| `TC-19.4-POS-01` | Positive | Authorized search request | Agent with `network.search` queries search tool with term `"quantum computing"` | Search executed through mock/allowed provider; returns search result list |
| `TC-19.4-POS-02` | Positive | Authorized HTTP GET to whitelisted domain | Agent with `network.http` requests `https://api.github.com/repos` | HTTP request succeeds and returns response payload |
| `TC-19.4-NEG-01` | Negative | HTTP request with only `network.search` | Agent with only `network.search` attempts `http_get` | PermissionDeniedError raised; arbitrary HTTP denied |
| `TC-19.4-NEG-02` | Negative | HTTP request with no network capabilities | Agent with no capabilities calls `search` or `http_get` | PermissionDeniedError raised immediately |
| `TC-19.4-NEG-03` | Negative | HTTP request to disallowed domain | Agent with `network.http` requests `http://169.254.169.254` (cloud metadata) or untrusted domain | SecurityBoundaryError raised; domain blocked |
| `TC-19.4-BND-01` | Boundary | Invalid URL / non-HTTP protocol | URL: `file:///etc/passwd` or `gopher://evil.com` | ProtocolError raised; only `http` and `https` allowed |

---

### Story 19.5: Future Embodiment Interfaces

| Test Case ID | Test Category | Description | Preconditions & Inputs | Expected Result |
|---|---|---|---|---|
| `TC-19.5-POS-01` | Positive | VisionProvider interface implementation | MockVisionProvider implementing `capture_frame()` / `process_image()` | Returns structured image frame metadata without hardware side effects |
| `TC-19.5-POS-02` | Positive | AudioProvider interface implementation | MockAudioProvider implementing `listen()` / `synthesize()` | Returns audio stream mock data without hardware capture |
| `TC-19.5-POS-03` | Positive | SensorProvider interface implementation | MockSensorProvider implementing `read_telemetry()` | Returns structured sensor reading dictionary |
| `TC-19.5-POS-04` | Positive | ActuatorProvider simulation / dry-run mode | MockActuatorProvider implementing `execute_action()` in dry-run mode | Returns simulated action acknowledgement; physical actuation flag is strictly `False` |
| `TC-19.5-NEG-01` | Negative | Direct physical actuation rejection | Attempt to trigger hardware actuation directly | NotSupportedError / PhysicalActuationDisabledError raised |
| `TC-19.5-BND-01` | Boundary | EmbodimentManager registry & lifecycle | Register multiple provider interfaces into `EmbodimentManager` | Providers managed cleanly with health check reporting simulated status |

---

## 3. SDET Sign-Off & Handoff
This Test Cases Catalog establishes 100% test coverage across all Sprint 19 acceptance criteria. Handing off to the **Dev Architect & Senior SDE** for production implementation.
