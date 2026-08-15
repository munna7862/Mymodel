# Test Cases Catalog: Sprint 01 — ModelProvider Abstraction Layer

## Document Metadata
- **Phase:** Phase 1 (Agent Core & Identity API)
- **Sprint:** Sprint 01
- **Target Area:** `src/nova/model/` (`provider.py`, `schemas.py`, `ollama.py`, `mock.py`)
- **Author:** SDET Architect
- **Status:** APPROVED & READY FOR DEV IMPLEMENTATION

---

## 1. Test Strategy & Architecture Overview

Sprint 01 establishes the vendor-agnostic foundation for model inference across Project NOVA. The test suite is architected with strict isolation principles:

1. **Hermetic Unit Test Suite (`tests/unit/test_model_provider.py`):**
   - 100% offline, GPU-free, and Ollama-free execution.
   - Uses `MockProvider` and `unittest.mock` / `respx` / native mock transports for `httpx.AsyncClient`.
   - Validates contract enforcement, Pydantic runtime schema validations, retry/backoff math, streaming decoding, and async cancellation.

2. **Integration Test Suite (`tests/integration/test_ollama_provider.py`):**
   - Marked with `@pytest.mark.integration` and `@pytest.mark.hardware`.
   - Validates live communication with the local Ollama daemon (`http://127.0.0.1:11434`) and model `nchapman/dolphin3.0-qwen2.5:3b`.
   - Gracefully skipped when running in CPU-only / offline CI environments if Ollama is not reachable.

---

## 2. Test Cases Matrix

### A. Positive Paths (Happy Path Scenarios)

| Test ID | Test Scenario | Input / Pre-conditions | Expected Output | Classification |
|---|---|---|---|---|
| `TC-S01-HP-01` | **Abstract Contract Enforcement** | Subclass inheriting `ModelProvider` implementing all abstract methods (`generate`, `stream`, `health`, `model_info`). | Class instantiates cleanly; cannot instantiate base class directly. | Unit / Contract |
| `TC-S01-HP-02` | **Pydantic Schema Validation** | Valid `GenerationRequest(prompt="Hello", max_tokens=100, temperature=0.7)`. | Schema passes validation; defaults for system prompt, top_p, and stop tokens populate correctly. | Unit / Schema |
| `TC-S01-HP-03` | **MockProvider Deterministic Generation** | `MockProvider.generate()` with preset response mapping or default generator. | Returns `GenerationResult` with `text`, `model_name`, `TokenUsage`, and `TimingMetrics`. | Unit / Fast Mock |
| `TC-S01-HP-04` | **MockProvider Async Streaming** | `MockProvider.stream()` with configured multi-token sequence. | Yields `AsyncIterator[str]` emitting exact token deltas in sequence. | Unit / Fast Mock |
| `TC-S01-HP-05` | **MockProvider Health & Info** | `MockProvider.health()` and `model_info()`. | Returns `HealthStatus(healthy=True)` and `ModelInfo(model_name="mock-model")`. | Unit / Fast Mock |
| `TC-S01-HP-06` | **OllamaProvider Synchronous Generation** | Mocked `httpx` HTTP 200 response to `/api/generate` with valid Ollama JSON payload. | Returns `GenerationResult` with parsed response text, token counts, and latency telemetry. | Unit / Mock Transport |
| `TC-S01-HP-07` | **OllamaProvider Streaming Generation** | Mocked `httpx` streaming response returning NDJSON chunks: `{"response": "token", "done": false}` followed by `{"done": true, ...}`. | Yields each token delta sequentially; calculates TTFT and total generation duration. | Unit / Mock Transport |
| `TC-S01-HP-08` | **OllamaProvider Health Check** | Mocked `httpx` HTTP 200 response to `/api/tags`. | Returns `HealthStatus(healthy=True, latency_ms=...)`. | Unit / Mock Transport |
| `TC-S01-HP-09` | **OllamaProvider Model Info** | Mocked `httpx` HTTP 200 response to `/api/show`. | Returns structured `ModelInfo` with parameter size, quantization, and context length. | Unit / Mock Transport |
| `TC-S01-HP-10` | **Live Ollama Integration Generation** | Live Ollama daemon running on `127.0.0.1:11434` with `nchapman/dolphin3.0-qwen2.5:3b`. | Returns non-empty `GenerationResult` within baseline latency bounds. | Integration / Live |

---

### B. Negative Paths (Failure & Error Handling Scenarios)

| Test ID | Test Scenario | Input / Pre-conditions | Expected Output | Classification |
|---|---|---|---|---|
| `TC-S01-NP-01` | **Invalid GenerationRequest Schema** | `GenerationRequest(prompt="", temperature=2.5)` (invalid temperature or empty prompt). | Raises `pydantic.ValidationError` with descriptive field violation. | Unit / Schema |
| `TC-S01-NP-02` | **Connection Refused / Daemon Offline** | `OllamaProvider.generate()` when target URL `127.0.0.1:11434` is unreachable. | Catches `httpx.ConnectError`, retries per policy, and raises structured `ModelConnectionError`. | Unit / Mock Transport |
| `TC-S01-NP-03` | **Request Timeout Handling** | `OllamaProvider.generate()` when response exceeds configured `timeout_seconds`. | Catches `httpx.TimeoutException`, aborts cleanly, and raises `ModelTimeoutError`. | Unit / Mock Transport |
| `TC-S01-NP-04` | **Transient 5xx HTTP Retries** | Mocked endpoint returning two 503 errors followed by 200 OK. | Exponential backoff retry handler executes 3 attempts and successfully recovers without crashing. | Unit / Mock Transport |
| `TC-S01-NP-05` | **Exhausted 5xx HTTP Retries** | Mocked endpoint persistently returning 500 Internal Server Error exceeding `max_retries`. | Exhausts retry budget and raises structured `ModelProviderError` with HTTP status and message. | Unit / Mock Transport |
| `TC-S01-NP-06` | **Malformed NDJSON Stream Chunk** | Streaming chunk contains corrupted/non-JSON data. | Logs structured error warning, skips or raises `ModelStreamError` without crashing the runtime loop. | Unit / Mock Transport |
| `TC-S01-NP-07` | **MockProvider Injected Failure** | `MockProvider` configured with `error_to_raise = ModelProviderError("Synthetic failure")`. | Raises specified exception on `generate()` or `stream()` call. | Unit / Fast Mock |

---

### C. Boundary & Edge Cases (Concurrency, Limits, Cancellation)

| Test ID | Test Scenario | Input / Pre-conditions | Expected Output | Classification |
|---|---|---|---|---|
| `TC-S01-BC-01` | **Async Request Cancellation During Stream** | Async task running `OllamaProvider.stream()` cancelled mid-stream via `task.cancel()`. | Underlying `httpx` response stream cleanly closes; raises `asyncio.CancelledError` without resource leaks. | Unit / Async |
| `TC-S01-BC-02` | **Async Request Cancellation During Generate** | Async task running `OllamaProvider.generate()` cancelled during waiting for response. | Clean cancellation; client connection pool remains intact. | Unit / Async |
| `TC-S01-BC-03` | **Strict Decoupling Verification** | Inspect `ModelProvider` class and subclasses via reflection (`dir(ModelProvider)`). | Assert `"embed"` not in attributes, ensuring embeddings are not coupled to generation interface. | Unit / Architecture |
| `TC-S01-BC-04` | **Zero-Length & Whitespace Prompts** | `GenerationRequest` with whitespace-only prompt. | Validated at boundary or handled deterministically without stalling provider. | Unit / Boundary |
| `TC-S01-BC-05` | **Token Timing & Throughput Math** | Stream response taking 500ms for first chunk and emitting 20 tokens in 1000ms total. | Result metadata calculates TTFT $\approx$ 0.5s, Throughput $\approx$ 20 tok/sec, Prompt Tokens and Eval Tokens recorded. | Unit / Telemetry |
| `TC-S01-BC-06` | **Context Window Limits Guardrail** | `GenerationRequest` specifying `max_tokens` exceeding model context window or negative tokens. | Validated by schema (`Field(gt=0, le=4096)`). | Unit / Boundary |

---

## 3. Automation Execution Commands & Quality Gates

```bash
# Execute hermetic unit tests (offline CI mode)
pytest tests/unit/test_model_provider.py -v --tb=short

# Execute full suite including integration (requires local Ollama)
pytest tests/ -v --tb=short

# Quality Gate Standard:
# - Zero failures (100% pass rate)
# - Zero unhandled asyncio warnings
# - Fast execution (< 5 seconds for unit suite)
```
