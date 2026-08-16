# API Contracts - Sprint 27: Modern Web GUI Dashboard, Live Cognitive Graph & Mission Command Center

## 1. REST Endpoints

### 1.1 2D Cognitive Knowledge Graph Endpoints

#### `GET /api/v1/graph`
Retrieves full set of entity nodes and directed semantic relation edges for 2D force-directed canvas rendering.

**Response Schema (`KnowledgeGraphResponse`):**
```json
{
  "nodes": [
    {
      "id": "nova_core",
      "label": "Nova Cognitive Agent",
      "entity_type": "agent",
      "confidence": 1.0,
      "valid_from": null,
      "valid_until": null,
      "provenance": null,
      "attributes": {
        "version": "2.0",
        "status": "active"
      }
    }
  ],
  "edges": [
    {
      "source": "nova_core",
      "target": "react_planner",
      "relation": "orchestrates",
      "weight": 1.0,
      "attributes": {}
    }
  ],
  "total_nodes": 11,
  "total_edges": 11
}
```

#### `GET /api/v1/graph/search?query={keyword}`
Searches entities and matching subgraphs by label, ID, or entity type.

**Response Schema (`KnowledgeGraphSearchResponse`):**
```json
{
  "nodes": [...],
  "edges": [...],
  "query": "react",
  "match_count": 1
}
```

#### `GET /api/v1/graph/node/{node_id}`
Returns granular metadata, temporal validity, and epistemic confidence for a specific node.

---

### 1.2 Hardware Telemetry & Training Metrics

#### `GET /api/v1/telemetry/hardware`
Returns live GPU/CPU/RAM utilization, VRAM buffer metrics, and die thermals.

**Response Schema (`HardwareTelemetryResponse`):**
```json
{
  "gpu_available": true,
  "device_name": "NVIDIA GeForce RTX 3050 Laptop GPU",
  "vram_allocated_mb": 1420.5,
  "vram_reserved_mb": 2048.0,
  "vram_total_mb": 6144.0,
  "vram_utilization_pct": 23.12,
  "gpu_temperature_c": 48.5,
  "ram_used_gb": 7.4,
  "ram_total_gb": 16.0,
  "ram_utilization_pct": 46.25,
  "cpu_utilization_pct": 14.5,
  "timestamp": 1771147200.0
}
```

#### `GET /api/v1/training/metrics`
Returns loss history and validation perplexity points for the QLoRA/DPO training visualizer chart.

---

### 1.3 Mission Command Center

#### `POST /api/v1/missions`
Submits an autonomous research mission goal with ReAct DAG planning.

**Request Schema (`MissionLaunchRequest`):**
```json
{
  "goal": "Investigate transformer scaling laws and synthesize empirical benchmarks",
  "max_steps": 4,
  "interactive": false,
  "dry_run": false
}
```

**Response Schema (`MissionSummaryResponse` - HTTP 202 Accepted):**
```json
{
  "mission_id": "mis-1771147200000",
  "goal": "Investigate transformer scaling laws and synthesize empirical benchmarks",
  "status": "RUNNING",
  "created_at": 1771147200.0,
  "completed_at": null,
  "total_steps": 4,
  "completed_steps": 1
}
```

#### `GET /api/v1/missions/{mission_id}`
Returns step-by-step DAG execution progress, tool outputs, and generated research report artifacts.

#### `POST /api/v1/missions/{mission_id}/stop`
Aborts an active mission run.

---

## 2. WebSocket Protocols

### 2.1 Live Cognitive Stream: `ws://{host}:{port}/ws/live`

#### Client $\rightarrow$ Server Action Frames
- Ping Heartbeat: `{"action": "ping"}`
- Subscribe Filter: `{"action": "subscribe", "categories": ["thought", "mission"]}`
- Get History: `{"action": "get_history", "limit": 50}`
- Emit Event: `{"action": "emit", "event": {"category": "thought", "title": "...", "content": "..."}}`

#### Server $\rightarrow$ Client Broadcast Frames
```json
{
  "type": "live_event",
  "event": {
    "id": "evt-1771147200000",
    "category": "thought",
    "title": "Epistemic Goal Deconstruction",
    "content": "Decomposing goal into topological sub-goals...",
    "metadata": {},
    "timestamp": 1771147200.0
  }
}
```
