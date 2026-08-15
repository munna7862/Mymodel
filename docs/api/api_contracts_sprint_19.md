# API & Module Contracts — Sprint 19: Capability-Based Sandboxed Tools & Embodiment

## Overview
This document specifies the internal and external interface contracts for Sprint 19 (Sandboxed Tools & Embodiment Interfaces). All interfaces enforce strict type validation, default-deny security, and structured responses.

---

## 1. Tool Policy & Audit Logger Contracts (`nova.tools.policy`)

### `ToolCapability` (Enum)
```python
class ToolCapability(str, Enum):
    WORKSPACE_READ = "workspace.read"
    WORKSPACE_WRITE = "workspace.write"
    WORKSPACE_EXECUTE_PYTHON = "workspace.execute_python"
    WORKSPACE_EXECUTE_TESTS = "workspace.execute_tests"
    NETWORK_SEARCH = "network.search"
    NETWORK_HTTP = "network.http"
    SYSTEM_POWER = "system.power"
    EMBODIMENT_READ = "embodiment.read"
    EMBODIMENT_ACTUATE = "embodiment.actuate"
```

### `AuditRecord` (Data Contract)
```json
{
  "request_id": "req-9a8f23b14c52",
  "caller_id": "agent.nova",
  "tool_name": "workspace_read_file",
  "capabilities_required": ["workspace.read"],
  "capabilities_granted": ["workspace.read", "workspace.write"],
  "decision": "ALLOWED",
  "arguments_summary": {
    "path": "src/nova/main.py"
  },
  "execution_result": "SUCCESS",
  "error_message": null,
  "duration_ms": 3.42,
  "timestamp": "2026-08-15T10:45:00.000Z"
}
```

---

## 2. Tool Registry Contract (`nova.tools.registry`)

### `ToolRegistry.execute`
- **Parameters:**
  - `tool_name` (`str`): Target tool identifier.
  - `arguments` (`Optional[Dict[str, Any]]`): Input parameter dictionary.
  - `granted_capabilities` (`Optional[Set[str]]`): Granted capability permissions.
  - `caller_id` (`str`): Requesting agent identifier.
- **Returns:** Tool execution result.
- **Exceptions:**
  - `KeyError`: If `tool_name` is not registered.
  - `PermissionDeniedError`: If required capability is not granted (Default Deny).
  - `CommandBlockedError`: If secondary command blocklist pattern is matched.
  - `SecurityBoundaryError`: If sandboxed filesystem or network boundaries are violated.

---

## 3. Filesystem Tools Contract (`nova.tools.filesystem`)

### `ReadFileTool` (`workspace_read_file`)
- **Required Capability:** `workspace.read`
- **Request Parameters:**
  - `path` (`str`): Relative or absolute path strictly within workspace root.
  - `max_bytes` (`int`, default: 10485760): Maximum bytes to read.
  - `offset` (`int`, default: 0): Byte offset.
- **Response:** `str` (file contents).

### `WriteFileTool` (`workspace_write_file`)
- **Required Capability:** `workspace.write`
- **Request Parameters:**
  - `path` (`str`): File destination path within workspace.
  - `content` (`str`): Text payload to write.
  - `overwrite` (`bool`, default: True): Overwrite flag.
  - `max_bytes` (`int`, default: 10485760): Maximum payload limit.
- **Response:**
  ```json
  {
    "path": "data/test.txt",
    "bytes_written": 1240,
    "status": "written"
  }
  ```

### `ListDirectoryTool` (`workspace_list_dir`)
- **Required Capability:** `workspace.read`
- **Request Parameters:**
  - `path` (`str`, default: `"."`): Directory path inside workspace.
  - `recursive` (`bool`, default: False): Recursive listing flag.
  - `max_entries` (`int`, default: 500): Max items.
- **Response:** `List[Dict[str, Any]]` with `name`, `path`, `is_dir`, `size_bytes`.

---

## 4. Shell Execution Tool Contract (`nova.tools.shell`)

### `SandboxedShellTool` (`workspace_execute_command`)
- **Required Capability:** `workspace.execute_python`
- **Request Parameters:**
  - `command` (`List[str] | str`): Binary name and argument array (e.g. `["python", "-m", "pytest"]`).
  - `timeout_seconds` (`float`, default: 5.0): Subprocess execution timeout.
  - `working_dir` (`str`, default: `"."`): Directory relative to workspace.
  - `max_output_chars` (`int`, default: 8192): Output truncation threshold.
- **Response:**
  ```json
  {
    "exit_code": 0,
    "stdout": "Python 3.11.9\n",
    "stderr": "",
    "duration_ms": 142.5,
    "truncated": false,
    "working_dir": "."
  }
  ```

---

## 5. Network Tools Contract (`nova.tools.web`)

### `WebSearchTool` (`web_search`)
- **Required Capability:** `network.search`
- **Request Parameters:**
  - `query` (`str`): Query string.
  - `max_results` (`int`, default: 5): Maximum count.
- **Response:** `List[Dict[str, str]]` with `title`, `url`, `snippet`.

### `HttpRequestTool` (`http_request`)
- **Required Capability:** `network.http`
- **Request Parameters:**
  - `url` (`str`): Target HTTP/HTTPS URL.
  - `method` (`str`, default: `"GET"`): Method (`GET`, `POST`, `HEAD`).
  - `headers` (`Optional[Dict[str, str]]`): Custom headers.
  - `body` (`Optional[str]`): Payload body.
  - `timeout_seconds` (`float`, default: 5.0): Timeout limit.
- **Response:**
  ```json
  {
    "status_code": 200,
    "url": "https://api.example.com/data",
    "method": "GET",
    "body": "...",
    "headers": {"content-type": "application/json"}
  }
  ```

---

## 6. Embodiment Interfaces Contract (`nova.embodiment`)

### `VisionProvider` / `MockVisionProvider`
- `capture_frame() -> VisionFrame(frame_id, width, height, channels, data_format, metadata, timestamp)`
- `get_resolution() -> Tuple[int, int]`

### `AudioProvider` / `MockAudioProvider`
- `capture_audio(duration_ms) -> AudioBuffer(buffer_id, sample_rate_hz, channels, duration_ms, format, metadata, timestamp)`
- `synthesize_speech(text) -> AudioBuffer(...)`

### `SensorProvider` / `MockSensorProvider`
- `read_telemetry() -> List[SensorTelemetry(sensor_id, sensor_type, readings, units, timestamp)]`
- `list_sensors() -> List[str]`

### `ActuatorProvider` / `SafeSimulatedActuatorProvider`
- `execute_action(command: ActuatorCommand) -> ActuatorResult`
- **Safety Interlock:** Physical actuation (`is_dry_run=False` or hardware control) raises `PhysicalActuationDisabledError`.
