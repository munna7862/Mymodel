# API Contracts: Sprint 02 — Identity Engine & Asynchronous FastAPI Server

## Document Metadata
- **Phase:** Phase 1 (Agent Core & Identity API)
- **Sprint:** Sprint 02
- **Target Area:** `src/nova/api/`, `src/nova/identity/`, `src/nova/agent/`
- **Author:** Dev Architect & Senior SDE
- **Status:** APPROVED & IMPLEMENTED

---

## 1. REST Endpoints Overview

All REST endpoints are rooted under `/api/v1`.

### A. Service Health Check (`GET /api/v1/health`)
Checks the live operational state of the FastAPI server and the underlying `ModelProvider`.

- **HTTP Method:** `GET`
- **Path:** `/api/v1/health`
- **Request Headers:** None
- **Response Schema:**
```json
{
  "status": "healthy",
  "provider_health": {
    "healthy": true,
    "provider_name": "MockProvider",
    "model_name": "mock-dolphin-3b",
    "latency_ms": 0.1,
    "message": "MockProvider operational."
  },
  "uptime_seconds": 12.45
}
```
- **Response Codes:**
  - `200 OK`: Server and model provider operational.

---

### B. Agent Status (`GET /api/v1/status`)
Retrieves runtime agent metadata, semantic version, and configured default model.

- **HTTP Method:** `GET`
- **Path:** `/api/v1/status`
- **Response Schema:**
```json
{
  "agent_name": "Nova",
  "agent_version": "1.0.0",
  "uptime_seconds": 12.45,
  "active_model": "mock-dolphin-3b",
  "is_ready": true
}
```
- **Response Codes:**
  - `200 OK`: Status retrieved successfully.

---

### C. Agent Identity Card (`GET /api/v1/identity`)
Exposes the public identity card, cognitive traits, and principles count.

- **HTTP Method:** `GET`
- **Path:** `/api/v1/identity`
- **Response Schema:**
```json
{
  "name": "Nova",
  "version": "1.0.0",
  "description": "Autonomous cognitive intelligence agent engineered for deep analytical reasoning, transparent decision-making, and robust problem solving.",
  "traits": [
    "Analytical",
    "Disciplined",
    "Transparent",
    "Empathetic & Constructive"
  ],
  "principles_count": 5,
  "communication_style": "Professional, incisive, and engaging"
}
```
- **Response Codes:**
  - `200 OK`: Public identity card retrieved.

---

### D. Chat Completion (`POST /api/v1/chat`)
Executes synchronous or streaming conversational completions with full persona context and history support.

- **HTTP Method:** `POST`
- **Path:** `/api/v1/chat`
- **Request Body (JSON):**
```json
{
  "message": "Explain the role of immutable identity in autonomous agents.",
  "history": [
    {
      "role": "user",
      "content": "Hello!"
    },
    {
      "role": "assistant",
      "content": "Greetings. How may I assist your engineering goals today?"
    }
  ],
  "stream": false,
  "temperature": 0.7,
  "max_tokens": 1024,
  "top_p": 0.9
}
```

#### Synchronous Response (`stream = false`):
- **Media Type:** `application/json`
- **Response Body:**
```json
{
  "response": "Immutable identity provides a non-negotiable normative anchor...",
  "model": "mock-dolphin-3b",
  "usage": {
    "prompt_tokens": 120,
    "completion_tokens": 45,
    "total_tokens": 165
  },
  "timing": {
    "time_to_first_token_ms": 1.0,
    "total_duration_ms": 12.5,
    "tokens_per_second": 3600.0
  },
  "finish_reason": "stop"
}
```

#### Streaming Response (`stream = true`):
- **Media Type:** `text/event-stream`
- **Stream Format (SSE):**
```text
data: {"delta": "Immutable", "done": false}

data: {"delta": " identity", "done": false}

data: {"delta": " provides", "done": false}

data: {"delta": "", "done": true}

data: [DONE]
```

---

## 2. WebSocket Protocol (`WS /api/v1/ws/chat`)

Bidirectional JSON streaming protocol with connection multiplexing and client-side abort capabilities.

- **Path:** `/api/v1/ws/chat`

### Client Message Types
1. **Chat Request:**
```json
{
  "action": "chat",
  "message": "Deconstruct this architecture.",
  "history": [],
  "temperature": 0.7,
  "max_tokens": 512
}
```
2. **Heartbeat Ping:**
```json
{
  "action": "ping"
}
```
3. **Abort Stream:**
```json
{
  "action": "abort"
}
```

### Server Message Types
1. **Connected Ack:**
```json
{
  "type": "connected",
  "message": "Connected to NovaAgent (Nova v1.0.0)."
}
```
2. **Token Delta:**
```json
{
  "type": "token",
  "delta": " token_text"
}
```
3. **Completion Done:**
```json
{
  "type": "done",
  "metadata": {
    "total_tokens": 24,
    "elapsed_ms": 45.2,
    "model": "mock-dolphin-3b"
  }
}
```
4. **Heartbeat Pong:**
```json
{
  "type": "pong",
  "timestamp": 1755250000.0
}
```
5. **Aborted Confirmation:**
```json
{
  "type": "aborted",
  "message": "Active generation aborted."
}
```
6. **Error Frame:**
```json
{
  "type": "error",
  "code": "INVALID_MESSAGE",
  "message": "The 'message' field is required and cannot be empty."
}
```

---

## 3. Standardized Error Envelope

All HTTP 4xx and 5xx errors conform to the standard error envelope:
```json
{
  "success": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request payload failed validation schema.",
    "details": [...]
  },
  "status_code": 422
}
```
