# Phase 1 Plan: Agent Core, Identity System & Local API

## 1. Executive Objective
Build the core Python orchestrator for Project NOVA, introducing the decoupled `ModelProvider` abstraction layer, mutable Identity and Personality configuration system, and an asynchronous FastAPI REST/WebSocket server for local communication.

---

## 2. Technical Architecture & Component Design
```text
┌──────────────────────────────────────────────────────────┐
│                   FASTAPI LOCAL SERVER                   │
│         /api/v1/chat  |  /api/v1/status  |  /ws          │
├──────────────────────────────────────────────────────────┤
│                    NOVA AGENT CORE                       │
│  ├── IdentityManager (YAML principles, drives, traits)   │
│  ├── ContextBuilder (system prompt + active persona)     │
│  └── ModelProvider Interface                             │
│       ├── OllamaProvider (async httpx / native client)   │
│       └── TransformersProvider (local Hugging Face stub) │
└──────────────────────────────────────────────────────────┘
```

---

## 3. Scope & Deliverables
1. **Model Abstraction Layer (`src/nova/model/`):**
   * Abstract Base Class `ModelProvider` with `generate()`, `stream()`, `embed()`, and `health()`.
   * `OllamaProvider` implementation with timeout, retry backoff, and token counter.
2. **Identity & Persona Engine (`src/nova/identity/`):**
   * Configurable `identity.yaml` defining name, core principles, curiosity/skepticism traits, and conversational style.
   * `IdentityManager` validating traits with Pydantic schemas.
3. **Agent Orchestrator (`src/nova/agent/`):**
   * `NovaAgent` coordinating prompt construction, persona injection, and model querying.
4. **FastAPI Application (`src/nova/api/`):**
   * Standard endpoints: `POST /api/v1/chat`, `GET /api/v1/health`, `GET /api/v1/identity`.
   * Streaming WebSocket endpoint for real-time token streaming.
5. **Testing Suite:** Comprehensive unit & integration tests using `pytest` and `httpx.AsyncClient`.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] `ModelProvider` abstraction allows mock injection for testing without a running GPU daemon.
- [ ] Identity YAML successfully modifies the persona without requiring prompt hardcoding.
- [ ] FastAPI `/api/v1/chat` responds synchronously and streams via WebSockets.
- [ ] Pydantic request/response validation guarantees zero runtime schema errors.
- [ ] 100% test coverage on API routes and identity loading.
