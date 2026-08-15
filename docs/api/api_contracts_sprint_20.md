# Sprint 20: API & Interface Contracts

## 1. EventBus & Telemetry Contracts

### `TelemetryEvent` Schema
```json
{
  "event_id": "c1f728c4-87be-4bc1-90a6-1219b165b4c1",
  "event_type": "thought_step | agent_role_turn | tool_execution | memory_consolidation | training_event | mission_progress | system_status | error_logged",
  "source_component": "orchestrator | mission_runner | memory | tools | scheduler",
  "timestamp": "2026-08-15T11:15:00.000Z",
  "level": "INFO | WARNING | ERROR",
  "payload": {
    "key": "value"
  }
}
```

---

## 2. WebSocket Telemetry Endpoint

- **Path:** `/api/v1/ws/telemetry`
- **Protocol:** WebSocket
- **Initial Connection Handshake Response:**
```json
{
  "type": "telemetry_connected",
  "timestamp": 1755256500.0
}
```
- **Stream Frame Payload:**
```json
{
  "type": "event",
  "data": {
    "event_id": "...",
    "event_type": "agent_role_turn",
    "source_component": "orchestrator",
    "timestamp": "2026-08-15T11:15:02.000Z",
    "level": "INFO",
    "payload": {
      "action": "completed_sequential_pipeline",
      "status": "success",
      "duration_ms": 320.5
    }
  }
}
```

---

## 3. Mission Runner Contracts

### `MissionResult` Schema
```json
{
  "mission_id": "mission_a1b2c3d4",
  "goal": "Investigate quantum computing benchmarks",
  "status": "completed | failed",
  "synthesis_report": "# Synthesis\n...",
  "sources": ["tool:web_search", "tool:filesystem_read"],
  "confidence_score": 0.91,
  "contradictions_logged": 0,
  "training_samples_created": 1,
  "steps_completed": 4,
  "duration_seconds": 12.4
}
```

---

## 4. CLI Subcommand Matrix

| Command | Arguments | Output / Action |
|---|---|---|
| `nova status` | `[--json]` | System status HUD or JSON payload |
| `nova mission "<goal>"` | `[--max-steps N]` | Executes research mission and outputs report |
| `nova chat` | `[--prompt "..."]` | Interactive or single-shot conversation session |
| `nova backup create` | `[--db-path PATH] [--backup-dir DIR]` | Creates atomic `.db` and `.sha256` |
| `nova backup list` | `[--backup-dir DIR]` | Lists backups with verification status |
| `nova backup restore <file>` | `[--target-db PATH]` | Restores verified backup |
| `nova serve` | `[--host H] [--port P]` | Boots FastAPI REST & WebSocket server |
