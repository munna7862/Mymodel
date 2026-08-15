# Sprint 01: ModelProvider Abstraction Layer

## Sprint Metadata
- **Phase:** Phase 1 (Agent Core & Identity API)
- **Sprint Goal:** Create a provider-independent generation interface with async Ollama support and fast mock testing.

## User Stories & Acceptance Criteria

### Story 1.1: Generation Provider Contract
`ModelProvider` must expose:
- `generate() -> GenerationResult`
- `stream() -> AsyncIterator[str]`
- `health()`
- `model_info()`

Do **not** place `embed()` on `ModelProvider`. Embeddings are a separate capability for Phase 2.

### Story 1.2: OllamaProvider
- Use `httpx.AsyncClient`.
- Handle timeout/retry/backoff.
- Parse streaming deltas.
- Return timing/token metadata.
- Support cancellation.

### Story 1.3: MockProvider
- Implement deterministic responses.
- Support streaming/error scenarios.
- Allow the entire unit suite to run without Ollama/GPU.

## Dev Deliverables
- `src/nova/model/provider.py`
- `src/nova/model/ollama.py`
- `src/nova/model/mock.py`
- typed Pydantic request/response schemas
- `tests/unit/test_model_provider.py`

## Definition of Done
- [ ] Provider contract is model/vendor agnostic.
- [ ] Embedding is not coupled to generation.
- [ ] Ollama and mock providers pass contract tests.
- [ ] Cancellation, timeout and retry paths are tested.
- [ ] 100% pytest pass rate.
