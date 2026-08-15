# API Contracts: Sprint 01 — ModelProvider Abstraction Layer

## 1. Overview
This document specifies the internal interface contracts, Pydantic schemas, and structured error boundaries for the vendor-agnostic `ModelProvider` abstraction layer, its asynchronous `OllamaProvider` implementation, and the deterministic `MockProvider`.

---

## 2. Core Python Interface Contract (`nova.model.provider`)

```python
class ModelProvider(ABC):
    @property
    @abstractmethod
    def model_name(self) -> str: ...

    @abstractmethod
    async def generate(self, request: GenerationRequest) -> GenerationResult: ...

    @abstractmethod
    async def stream(self, request: GenerationRequest) -> AsyncIterator[str]: ...

    @abstractmethod
    async def health(self) -> HealthStatus: ...

    @abstractmethod
    async def model_info(self) -> ModelInfo: ...

    async def close(self) -> None: ...
```

> [!IMPORTANT]
> **Decoupling Mandate:** `ModelProvider` strictly contains generation and introspection methods. Embeddings are decoupled and implemented in a dedicated vector provider interface in Phase 2.

---

## 3. Boundary Schemas (`nova.model.schemas`)

### A. `GenerationRequest`
```json
{
  "prompt": "Explain asynchronous event loops.",
  "system": "You are a helpful AI coding assistant.",
  "model_name": "nchapman/dolphin3.0-qwen2.5:3b",
  "max_tokens": 2048,
  "temperature": 0.7,
  "top_p": 0.9,
  "stop_sequences": ["\nUser:", "\nHuman:"],
  "extra_options": {
    "repeat_penalty": 1.1
  }
}
```

### B. `GenerationResult`
```json
{
  "text": "An asynchronous event loop manages execution...",
  "model_name": "nchapman/dolphin3.0-qwen2.5:3b",
  "usage": {
    "prompt_tokens": 24,
    "completion_tokens": 128,
    "total_tokens": 152
  },
  "timing": {
    "time_to_first_token_ms": 320.5,
    "total_duration_ms": 2840.12,
    "tokens_per_second": 45.07
  },
  "finish_reason": "stop",
  "metadata": {
    "created_at": "2026-08-15T05:30:00Z"
  }
}
```

### C. `HealthStatus`
```json
{
  "healthy": true,
  "provider_name": "OllamaProvider",
  "model_name": "nchapman/dolphin3.0-qwen2.5:3b",
  "latency_ms": 12.4,
  "message": "Ollama operational. Target model present."
}
```

### D. `ModelInfo`
```json
{
  "model_name": "nchapman/dolphin3.0-qwen2.5:3b",
  "parameter_size": "3.09B",
  "quantization": "Q4_K_M",
  "context_length": 4096,
  "family": "qwen2",
  "metadata": {
    "format": "gguf"
  }
}
```

---

## 4. Standardized Error Response Contracts (`nova.model.exceptions`)

All provider exceptions inherit from `ModelProviderError` and format structured output:

```json
{
  "success": false,
  "error": "Could not connect to Ollama daemon at http://127.0.0.1:11434. Ensure Ollama is running.",
  "code": "MODEL_CONNECTION_ERROR",
  "statusCode": 503
}
```

| Exception Class | Error Code | HTTP Equivalent | Description |
|---|---|---|---|
| `ModelProviderError` | `MODEL_PROVIDER_ERROR` | 500 | Generic backend or parsing error |
| `ModelConnectionError` | `MODEL_CONNECTION_ERROR` | 503 | Daemon unreachable or connection dropped |
| `ModelTimeoutError` | `MODEL_TIMEOUT_ERROR` | 504 | Request exceeded generation timeout limit |
| `ModelStreamError` | `MODEL_STREAM_ERROR` | 502 | Corrupted NDJSON delta or broken stream |
| `ModelConfigurationError` | `MODEL_CONFIGURATION_ERROR` | 400 / 404 | Missing model, invalid URL, or malformed parameter |
