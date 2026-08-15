# Sprint 01: ModelProvider Abstraction Layer

## Sprint Metadata
* **Phase:** Phase 1 (Agent Core & Identity API)
* **Sprint Goal:** Build the decoupled `ModelProvider` abstract base class and asynchronous `OllamaProvider` client with streaming, retry backoff, and mock support.

---

## User Stories & Acceptance Criteria

### Story 1.1: Abstract ModelProvider Interface
* **As a** Dev Architect,
* **I want to** define an abstract base class `ModelProvider`,
* **So that** the entire agent codebase interacts with models through a unified, vendor-agnostic interface.
* **Acceptance Criteria:**
  1. `ModelProvider` defines `async generate(prompt, params) -> GenerationResult`.
  2. `ModelProvider` defines `async stream(prompt, params) -> AsyncIterator[str]`.
  3. `ModelProvider` defines `async embed(text) -> List[float]`.
  4. Complete Pydantic request and response schemas with strict type safety.

### Story 1.2: Asynchronous OllamaProvider Client
* **As a** Developer,
* **I want to** implement `OllamaProvider` using `httpx.AsyncClient`,
* **So that** NOVA can generate completions and stream tokens asynchronously with exponential backoff.
* **Acceptance Criteria:**
  1. Handles connection timeouts and retries gracefully.
  2. Parses streaming chunks into clean string deltas.
  3. Emits token count and generation duration metadata.

### Story 1.3: MockProvider for High-Speed Unit Testing
* **As an** SDET Architect,
* **I want a** `MockModelProvider` implementation,
* **So that** test suites can run in milliseconds without requiring an active GPU or Ollama daemon.

---

## Dev Deliverables & File Changes
* `src/nova/model/provider.py`: Abstract `ModelProvider` and Pydantic schemas.
* `src/nova/model/ollama.py`: `OllamaProvider` async implementation.
* `src/nova/model/mock.py`: `MockModelProvider` for testing.
* `tests/unit/test_model_provider.py`: Unit tests for provider logic, error handling, and streaming.

---

## Definition of Done (DoD)
- [ ] `ModelProvider` abstraction fully functional with strict Pydantic types.
- [ ] Mock and real Ollama implementations tested.
- [ ] 100% pytest pass rate.
