# Sprint 02: Identity Engine & Asynchronous FastAPI Server

## Sprint Metadata
* **Phase:** Phase 1 (Agent Core & Identity API)
* **Sprint Goal:** Implement the YAML-based mutable Identity engine and FastAPI REST/WebSocket server for local conversational interaction.

---

## User Stories & Acceptance Criteria

### Story 2.1: Identity & Persona Configuration
* **As an** Agent Core,
* **I want to** load and validate identity traits, principles, and communication drives from `config/identity.yaml`,
* **So that** NOVA maintains a persistent, steerable personality outside model weights.
* **Acceptance Criteria:**
  1. `IdentityManager` parses YAML into validated Pydantic model (`curiosity`, `skepticism`, `drives`, `principles`).
  2. Renders dynamic system prompt without moralizing preambles.

### Story 2.2: FastAPI REST & WebSocket Endpoints
* **As a** User / UI Client,
* **I want to** interact with NOVA via `POST /api/v1/chat` and WebSocket `/ws/chat`,
* **So that** I can send prompts and receive real-time streaming responses.
* **Acceptance Criteria:**
  1. `POST /api/v1/chat` accepts prompt and returns full generated reply with timing metrics.
  2. WebSocket `/ws/chat` streams tokens in real time.
  3. `GET /api/v1/health` returns GPU/Ollama/Identity health status.

---

## Dev Deliverables & File Changes
* `config/identity.yaml`: Personality traits, principles, and communication rules.
* `src/nova/identity/manager.py`: `IdentityManager` and system prompt renderer.
* `src/nova/agent/orchestrator.py`: `NovaAgent` core orchestrator.
* `src/nova/api/routes.py`: FastAPI route definitions.
* `src/nova/api/websocket.py`: WebSocket streaming handler.
* `tests/integration/test_api_server.py`: Async integration tests using `httpx.AsyncClient`.

---

## Definition of Done (DoD)
- [ ] Identity YAML loaded and rendered into prompts.
- [ ] REST and WebSocket endpoints tested and functional.
- [ ] 100% green test suite.
