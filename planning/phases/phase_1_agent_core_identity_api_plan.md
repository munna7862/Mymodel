# Phase 1 Plan: Agent Core, Identity System & Local API

## 1. Executive Objective

Build the first real NOVA runtime around the validated local model.

Introduce:

- provider abstraction;
- identity/personality configuration;
- agent orchestration;
- local FastAPI API;
- streaming;
- health/status;
- testable boundaries.

## 2. Architecture

```text
FastAPI
  │
  ▼
NovaAgent
  ├── ContextBuilder
  ├── IdentityManager
  ├── ConversationState
  └── ModelProvider
        └── OllamaProvider
```

`TransformersProvider` is an interface/stub only in this phase. It becomes operational when Phase 8 requires direct Hugging Face training/inference.

## 3. Provider Design

Define:

```python
ModelProvider
  generate()
  stream()
  health()
  model_info()
```

Do not force `embed()` into the generation provider. Embeddings are a separate capability and belong to the memory/embedding layer.

Create a future-compatible:

```text
EmbeddingProvider
```

interface in Phase 2.

## 4. Identity System

Use `config/identity.yaml`.

Identity contains:

- name;
- stable principles;
- drives;
- personality traits;
- communication style;
- uncertainty policy.

Separate:

```text
Core identity
Mutable personality state
Conversation context
Memory
```

Do not put long-term memory into the identity prompt.

## 5. Sprint 1A: Runtime Skeleton

- package structure;
- configuration loader;
- structured logging;
- dependency injection;
- provider interfaces;
- typed request/response models.

## 6. Sprint 1B: Identity

- Pydantic identity schema;
- YAML loading;
- validation;
- runtime reload;
- deterministic prompt construction.

## 7. Sprint 2A: API

Endpoints:

```text
POST /api/v1/chat
GET  /api/v1/health
GET  /api/v1/status
GET  /api/v1/identity
WS   /api/v1/ws/chat
```

Local-only binding by default.

## 8. Sprint 2B: Tests

Test:

- provider mocking;
- identity loading;
- prompt construction;
- API validation;
- streaming;
- timeout;
- provider failure;
- cancellation.

## 9. Acceptance Gate

- [ ] Mock provider works without GPU/Ollama.
- [ ] Ollama provider works against Phase 0 baseline.
- [ ] Identity changes affect behavior without source-code prompt edits.
- [ ] API and WebSocket streaming work.
- [ ] Client disconnect cancels generation.
- [ ] API schemas validate malformed requests.
- [ ] 100% Phase 1 tests pass.

## 10. Exit Artifacts

```text
src/nova/
config/
tests/phase1/
reports/phase1.md
```
