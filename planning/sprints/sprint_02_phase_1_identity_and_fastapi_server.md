# Sprint 02: Identity Engine & Asynchronous FastAPI Server

## Sprint Metadata
- **Phase:** Phase 1 (Agent Core & Identity API)
- **Sprint Goal:** Implement validated identity configuration and a local conversational API.

## User Stories & Acceptance Criteria

### Story 2.1: Identity Configuration
Load `config/identity.yaml` into a validated model containing:
- stable principles;
- drives/traits;
- communication style;
- uncertainty policy.

Keep core identity separate from memory, conversation state and mutable runtime state.

### Story 2.2: Agent Orchestrator
Implement `NovaAgent` with explicit boundaries:

```text
Identity → ContextBuilder → ModelProvider
```

Do not embed long-term memory into identity configuration.

### Story 2.3: FastAPI REST/WebSocket
Endpoints:
- `POST /api/v1/chat`
- `GET /api/v1/health`
- `GET /api/v1/status`
- `GET /api/v1/identity`
- `WS /api/v1/ws/chat`

Support streaming and client cancellation.

## Dev Deliverables
- `config/identity.yaml`
- `src/nova/identity/manager.py`
- `src/nova/agent/orchestrator.py`
- `src/nova/api/routes.py`
- `src/nova/api/websocket.py`
- `tests/integration/test_api_server.py`

## Definition of Done
- [ ] Identity schema validates.
- [ ] Prompt rendering is deterministic.
- [ ] REST and WebSocket APIs work.
- [ ] Client cancellation is handled.
- [ ] Mock-provider API tests run without GPU.
- [ ] 100% green test suite.
