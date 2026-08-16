# Test Cases Catalog - Sprint 27: Modern Web GUI Dashboard, Live Cognitive Graph & Mission Command Center

## Document Metadata
- **Sprint:** Sprint 27 (Phase 19)
- **Role:** SDET Architect
- **Target Subsystem:** Web GUI Dashboard, Static Assets, WebSocket Live Stream, Knowledge Graph REST API, Hardware Telemetry, Training Metrics, Mission Command Center, CLI Dashboard Launcher
- **Test Frameworks:** `pytest`, `pytest-asyncio`, `httpx.AsyncClient`, `starlette.testclient.TestClient`

---

## 1. Test Suite Architecture & Strategy

The Sprint 27 test suite verifies the end-to-end functionality of Project NOVA's Web GUI Dashboard, static asset serving, real-time WebSocket communication channels, Knowledge Graph introspection, hardware telemetry reporting, training metrics tracking, and web mission launching.

```
tests/
├── unit/
│   ├── test_web_gui_routes.py         # REST endpoints (graph, telemetry, missions, metrics)
│   ├── test_web_gui_static.py         # Static asset serving & SPA HTML fallback
│   ├── test_live_websocket.py         # /ws/live real-time cognitive streaming
│   └── test_cli_dashboard.py          # CLI 'nova dashboard' / 'nova ui' commands
└── integration/
    └── test_dashboard_full_flow.py    # Multi-client WebSocket, mission control, graph query flow
```

---

## 2. Test Cases Catalog by User Story

### Story 27.1: Single-Page Application (SPA) Web Architecture & Static File Serving
| Test ID | Type | Scenario | Expected Behavior |
|---|---|---|---|
| `TC-27.1.01` | Positive | GET `/dashboard` and `/` | Returns HTTP 200 with `text/html` containing the dashboard SPA entry point (`index.html`). |
| `TC-27.1.02` | Positive | GET `/static/css/dashboard.css` | Returns HTTP 200 with `text/css` and design system stylesheet contents. |
| `TC-27.1.03` | Positive | GET `/static/js/app.js` and module scripts | Returns HTTP 200 with `application/javascript` / `text/javascript`. |
| `TC-27.1.04` | Positive | SPA deep link routing `/dashboard/graph`, `/dashboard/missions` | Falls back cleanly to serving `index.html` without HTTP 404. |
| `TC-27.1.05` | Negative | GET non-existent static resource `/static/does_not_exist.bin` | Returns HTTP 404 Not Found. |
| `TC-27.1.06` | Boundary | Static assets requested with path traversal `../../etc/passwd` | Sanitized or blocked with HTTP 404/400 by StaticFiles handler. |

### Story 27.2: Real-Time Cognitive Stream & WebSocket Live Bridge (`/ws/live`)
| Test ID | Type | Scenario | Expected Behavior |
|---|---|---|---|
| `TC-27.2.01` | Positive | WebSocket connect to `/ws/live` | Handshake succeeds, receives initial `connected` frame with agent name and version. |
| `TC-27.2.02` | Positive | Ping/Pong heartbeat on `/ws/live` | Sending `{"action": "ping"}` responds with `{"type": "pong", "timestamp": ...}`. |
| `TC-27.2.03` | Positive | Live event broadcast to `/ws/live` subscribers | Broadcast event (thought/critique/dream/verification/plan) is pushed to all connected clients. |
| `TC-27.2.04` | Positive | Subscription filter by category | Client sending `{"action": "subscribe", "categories": ["thought", "mission"]}` receives only matching event types. |
| `TC-27.2.05` | Negative | Malformed JSON frame sent to `/ws/live` | Receives `{"type": "error", "code": "INVALID_JSON"}` without socket termination. |
| `TC-27.2.06` | Negative | Unknown action sent to `/ws/live` | Receives `{"type": "error", "code": "UNKNOWN_ACTION"}`. |
| `TC-27.2.07` | Boundary | Multi-client disconnect and reconnect | Connection manager cleanly removes disconnected sockets without memory leak or broadcast crashes. |

### Story 27.3: Interactive 2D Knowledge Graph & Memory Explorer REST API
| Test ID | Type | Scenario | Expected Behavior |
|---|---|---|---|
| `TC-27.3.01` | Positive | GET `/api/v1/graph` | Returns HTTP 200 with structured JSON list of `nodes` (entities) and `edges` (relations), along with node counts. |
| `TC-27.3.02` | Positive | GET `/api/v1/graph/search?query=neural` | Returns HTTP 200 with matching entity subgraphs and highlighted nodes. |
| `TC-27.3.03` | Positive | GET `/api/v1/graph/node/{node_id}` | Returns HTTP 200 with entity details, confidence score, temporal validity, and memory provenance. |
| `TC-27.3.04` | Negative | GET `/api/v1/graph/node/{non_existent_id}` | Returns HTTP 404 with standardized error response. |
| `TC-27.3.05` | Boundary | GET `/api/v1/graph` on empty knowledge base | Returns HTTP 200 with empty nodes `[]` and edges `[]`, zero counts, no internal error. |

### Story 27.4: Hardware Telemetry, Training Metrics & Mission Command Center REST API
| Test ID | Type | Scenario | Expected Behavior |
|---|---|---|---|
| `TC-27.4.01` | Positive | GET `/api/v1/telemetry/hardware` | Returns HTTP 200 with GPU/CPU/RAM metrics (VRAM utilized/free, GPU temp, RAM usage, device name). |
| `TC-27.4.02` | Positive | GET `/api/v1/training/metrics` | Returns HTTP 200 with training loss history, validation perplexity, step timestamps, and learning rate. |
| `TC-27.4.03` | Positive | POST `/api/v1/missions` to launch mission | Returns HTTP 202/200 with new `mission_id`, initial state `RUNNING` or `QUEUED`, and target goal. |
| `TC-27.4.04` | Positive | GET `/api/v1/missions` and GET `/api/v1/missions/{mission_id}` | Returns list of missions or specific mission status with execution steps, DAG progress, and artifacts. |
| `TC-27.4.05` | Positive | POST `/api/v1/missions/{mission_id}/stop` | Returns HTTP 200, marks mission as `STOPPED` or `ABORTED`. |
| `TC-27.4.06` | Negative | POST `/api/v1/missions` with empty goal | Returns HTTP 422 Validation Error. |
| `TC-27.4.07` | Negative | GET `/api/v1/missions/{invalid_id}` | Returns HTTP 404 Not Found. |
| `TC-27.4.08` | Boundary | Hardware telemetry retrieval when GPU is unavailable (CPU-only fallback) | Returns clean fallback metrics (`gpu_available: false`, device: CPU) without throwing unhandled exceptions. |

### Story 27.5: CLI Web Dashboard Launcher (`nova dashboard`)
| Test ID | Type | Scenario | Expected Behavior |
|---|---|---|---|
| `TC-27.5.01` | Positive | `nova dashboard --help` | Displays command usage, `--host`, `--port`, `--no-browser`, `--mock` arguments. |
| `TC-27.5.02` | Positive | Launch dashboard runner in mock mode | Initializes FastAPI app with static mount and serves on designated port. |
| `TC-27.5.03` | Boundary | Invalid port string passed to `--port` | CLI parser raises argument validation error. |

---

## 3. SDET Quality Gate & Acceptance Criteria

To pass the Quality Gate:
1. All unit and integration test scripts must execute cleanly without network calls.
2. 100% test pass rate across the full repository test suite.
3. Zero flakiness in WebSocket and async streaming tests.
4. Clean teardown of all spawned async tasks, queues, and mock servers.
