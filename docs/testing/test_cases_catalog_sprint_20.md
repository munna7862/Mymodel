# Sprint 20: Pre-Development Test Cases Catalog

## Document Metadata
- **Sprint:** Sprint 20 (Unified Interactive Orchestrator, Live Research Missions & Production Dashboard)
- **Author:** SDET Architect
- **Status:** APPROVED & LOCKED FOR IMPLEMENTATION

---

## 1. Test Architecture & Scope

This catalog outlines test cases for the Phase 13 / Sprint 20 features:
1. `src/nova/orchestrator/events.py` (EventBus, TelemetryEvent, subscribers)
2. `src/nova/orchestrator/runner.py` (`NovaOrchestrator` runtime lifecycle & orchestration)
3. `src/nova/orchestrator/mission.py` (`ResearchMissionRunner`, `MissionPlan`, `MissionResult`)
4. `src/nova/api/websocket_telemetry.py` (WebSocket live telemetry stream)
5. `src/nova/ui/terminal_dashboard.py` (Rich/ANSI Terminal monitor & UI status renderer)
6. `src/nova/cli/main.py` (Unified CLI entrypoints)
7. `src/nova/memory/backup.py` (Atomic SQLite & adapter backup/restore engine)

---

## 2. Test Cases Specification

### Suite 20.1: EventBus & Telemetry Stream (`test_events.py` / `test_orchestrator.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-20.1.01` | Positive | Publish `TelemetryEvent` to `EventBus` with multiple subscribers. | All subscribers receive the structured event in non-blocking async manner. |
| `TC-20.1.02` | Positive | Filter events by `EventType` (e.g. `agent_role_turn`, `tool_execution`, `thought_step`). | Only matching subscribers receive filtered events. |
| `TC-20.1.03` | Boundary | Publish event when no subscribers are registered. | Event drops cleanly without raising exceptions or memory leak. |
| `TC-20.1.04` | Negative | Subscriber throws unhandled exception during event handling. | `EventBus` captures exception in error log without crashing the publisher or other listeners. |
| `TC-20.1.05` | Positive | Initialize `NovaOrchestrator` with memory, model provider, thought engine, tools, and scheduler. | Orchestrator boots all subsystems, registers default listeners, and reports `ready` status. |
| `TC-20.1.06` | Positive | Execute interactive query through `NovaOrchestrator.process_query()`. | Coordinates model generation, tool invocation if requested, emits telemetry events, and returns formatted response. |
| `TC-20.1.07` | Positive | Graceful shutdown of `NovaOrchestrator.shutdown()`. | All running background tasks receive cancellation, memory connections commit and close cleanly. |

---

### Suite 20.2: Autonomous Research Mission Runner (`test_mission_runner.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-20.2.01` | Positive | Deconstruct high-level goal into structured `MissionPlan` with sequential steps. | Returns valid `MissionPlan` with steps, target tools, and acceptance conditions. |
| `TC-20.2.02` | Positive | Execute multi-step research mission with sandboxed tool invocation. | Steps execute in order; tools (e.g. `SandboxedWebTool`, `SandboxedFilesystemTool`) run within capability limits. |
| `TC-20.2.03` | Positive | Generate synthesized research report with source citations and confidence metrics. | Produces markdown `MissionResult` detailing findings, sources, confidence score, and verification status. |
| `TC-20.2.04` | Positive | Automatic knowledge extraction into episodic/semantic SQLite memory. | Relevant experiences saved with `mission_id` provenance. |
| `TC-20.2.05` | Positive | Unresolved contradiction or low-confidence finding logged to `ErrorJournal`. | Contradiction logged with remediation hypothesis. |
| `TC-20.2.06` | Positive | Convert verified findings into training candidate format and submit to `DatasetCurator`. | Synthetic sample formatted with prompt/response and passed to curator subject to hard caps. |
| `TC-20.2.07` | Boundary | Mission step fails due to tool timeout or denied capability. | Runner catches error, attempts fallback step or gracefully terminates with partial report and error status. |
| `TC-20.2.08` | Negative | Maximum step iteration budget exceeded. | Mission halts cleanly with budget-exhausted warning without infinite loop. |

---

### Suite 20.3: Terminal Dashboard & WebSocket Telemetry (`test_dashboard.py` / `test_websocket.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-20.3.01` | Positive | Connect client to `/api/v1/ws/telemetry` and stream live events. | Client receives JSON-serialized `TelemetryEvent` stream matching active operations. |
| `TC-20.3.02` | Positive | Render `TerminalDashboard` frame containing memory stats, active agent role, governor telemetry, and tool logs. | Renders formatted terminal output without display glitches or buffer overflows. |
| `TC-20.3.03` | Boundary | Disconnect WebSocket client abruptly. | Server closes connection cleanly without throwing unhandled BrokenPipeError. |
| `TC-20.3.04` | Negative | Unauthorized or malformed WebSocket connection request. | Handshake rejected with proper WebSocket close code or HTTP 401/403. |

---

### Suite 20.4: CLI Entrypoints & Backup Utilities (`test_cli.py` / `test_backup.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-20.4.01` | Positive | Run `nova status` command. | Outputs system readiness, database paths, active model, and governor metrics. |
| `TC-20.4.02` | Positive | Create atomic database backup via `MemoryBackupManager.create_backup()`. | SQLite database is vacuumed/copied to timestamped archive with SHA256 checksum file. |
| `TC-20.4.03` | Positive | Restore database from valid backup archive via `MemoryBackupManager.restore_backup()`. | Database restored to clean state, verified by checksum. |
| `TC-20.4.04` | Negative | Restore from corrupted or tampered backup archive. | Checksum mismatch raises `IntegrityError` and aborts restore without corrupting existing database. |
| `TC-20.4.05` | Boundary | Backup destination directory does not exist. | Directory created automatically with proper filesystem permissions. |

---

## 3. Quality Gate Sign-Off Criteria
1. 100% of test cases implemented and passing without flaky behavior.
2. Zero regressions in the existing 419 test cases.
3. Strict type annotations and error handling contracts enforced across all new modules.
