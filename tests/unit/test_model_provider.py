"""Unit tests for ModelProvider abstraction layer, OllamaProvider, and MockProvider."""

import asyncio
import json
from typing import AsyncIterator
import pytest
import httpx
from pydantic import ValidationError

from nova.model.exceptions import (
    ModelConfigurationError,
    ModelConnectionError,
    ModelProviderError,
    ModelStreamError,
    ModelTimeoutError,
)
from nova.model.mock import MockProvider
from nova.model.ollama import OllamaProvider
from nova.model.provider import ModelProvider
from nova.model.schemas import (
    GenerationRequest,
    GenerationResult,
    HealthStatus,
    ModelInfo,
    TimingMetrics,
    TokenUsage,
)


# ---------------------------------------------------------------------------
# Story 1.1: Provider Contract & Schemas Tests
# ---------------------------------------------------------------------------


def test_abstract_contract_enforcement() -> None:
    """TC-S01-HP-01: ModelProvider cannot be instantiated directly without abstract methods."""
    with pytest.raises(TypeError):
        ModelProvider()  # type: ignore[abstract]


def test_strict_decoupling_no_embed() -> None:
    """TC-S01-BC-03: ModelProvider and implementations MUST NOT expose embed() methods."""
    assert not hasattr(ModelProvider, "embed")
    assert not hasattr(MockProvider, "embed")
    assert not hasattr(OllamaProvider, "embed")


def test_generation_request_valid_and_defaults() -> None:
    """TC-S01-HP-02: GenerationRequest validates properly with default values."""
    req = GenerationRequest(prompt="Explain unit testing.")
    assert req.prompt == "Explain unit testing."
    assert req.max_tokens == 2048
    assert req.temperature == 0.7
    assert req.top_p == 0.9
    assert req.stop_sequences == []
    assert req.system is None
    assert req.extra_options == {}


def test_generation_request_invalid_validation() -> None:
    """TC-S01-NP-01: GenerationRequest rejects empty prompts, negative/invalid temperatures, etc."""
    # Empty prompt
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="")

    # Whitespace only prompt
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="   \n\t  ")

    # Invalid temperature
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="test", temperature=-0.5)
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="test", temperature=3.0)

    # Invalid max_tokens
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="test", max_tokens=0)
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="test", max_tokens=10000)


# ---------------------------------------------------------------------------
# Story 1.3: MockProvider Unit Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mock_provider_generate_deterministic() -> None:
    """TC-S01-HP-03: MockProvider generates deterministic responses with token and timing metadata."""
    mock = MockProvider(
        model_name="mock-3b",
        default_response="Deterministic test answer.",
    )
    req = GenerationRequest(prompt="Hello there!")
    result = await mock.generate(req)

    assert isinstance(result, GenerationResult)
    assert result.text == "Deterministic test answer."
    assert result.model_name == "mock-3b"
    assert result.usage.prompt_tokens == 2
    assert result.usage.completion_tokens == 3
    assert result.usage.total_tokens == 5
    assert result.timing.total_duration_ms >= 0
    assert result.finish_reason == "stop"


@pytest.mark.asyncio
async def test_mock_provider_response_mapping() -> None:
    """TC-S01-HP-03: MockProvider uses response_mapping based on prompt keywords."""
    mock = MockProvider(
        response_mapping={
            "weather": "The weather is sunny.",
            "code": "print('hello')",
        }
    )
    res_weather = await mock.generate(GenerationRequest(prompt="What is the weather today?"))
    assert res_weather.text == "The weather is sunny."

    res_code = await mock.generate(GenerationRequest(prompt="Show me some python code"))
    assert res_code.text == "print('hello')"

    res_default = await mock.generate(GenerationRequest(prompt="Something completely different"))
    assert res_default.text == mock.default_response


@pytest.mark.asyncio
async def test_mock_provider_stream() -> None:
    """TC-S01-HP-04: MockProvider streams tokens sequentially."""
    mock = MockProvider(default_response="Alpha Beta Gamma")
    req = GenerationRequest(prompt="Stream test")

    chunks = []
    async for chunk in mock.stream(req):
        chunks.append(chunk)

    assert "".join(chunks) == "Alpha Beta Gamma"
    assert len(chunks) == 3


@pytest.mark.asyncio
async def test_mock_provider_health_and_info() -> None:
    """TC-S01-HP-05: MockProvider health check and model info."""
    mock = MockProvider(model_name="test-model")
    health = await mock.health()
    assert health.healthy is True
    assert health.provider_name == "MockProvider"
    assert health.model_name == "test-model"

    info = await mock.model_info()
    assert info.model_name == "test-model"
    assert info.parameter_size == "3.09B"
    assert info.quantization == "Q4_K_M"
    assert info.context_length == 4096


@pytest.mark.asyncio
async def test_mock_provider_error_injection() -> None:
    """TC-S01-NP-07: MockProvider raises configured synthetic errors."""
    mock = MockProvider(error_to_raise=ModelProviderError("Simulated failure"))

    with pytest.raises(ModelProviderError, match="Simulated failure"):
        await mock.generate(GenerationRequest(prompt="Trigger error"))

    with pytest.raises(ModelProviderError, match="Simulated failure"):
        async for _ in mock.stream(GenerationRequest(prompt="Trigger error")):
            pass

    health = await mock.health()
    assert health.healthy is False


# ---------------------------------------------------------------------------
# Story 1.2: OllamaProvider Unit Tests with Mock HTTP Transports
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ollama_provider_generate_mock_transport() -> None:
    """TC-S01-HP-06: OllamaProvider generate handles valid Ollama response."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/generate"
        body = json.loads(request.read())
        assert body["prompt"] == "Hello Ollama"
        assert body["stream"] is False
        assert body["options"]["temperature"] == 0.7

        return httpx.Response(
            status_code=200,
            json={
                "model": "nchapman/dolphin3.0-qwen2.5:3b",
                "created_at": "2026-08-15T05:00:00Z",
                "response": "Hello from mocked Ollama!",
                "done": True,
                "total_duration": 500000000,
                "load_duration": 10000000,
                "prompt_eval_count": 10,
                "prompt_eval_duration": 40000000,
                "eval_count": 25,
                "eval_duration": 450000000,
            },
        )

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client)

    result = await provider.generate(GenerationRequest(prompt="Hello Ollama"))
    assert result.text == "Hello from mocked Ollama!"
    assert result.usage.prompt_tokens == 10
    assert result.usage.completion_tokens == 25
    assert result.usage.total_tokens == 35
    assert result.timing.total_duration_ms == 500.0
    assert result.timing.time_to_first_token_ms == 50.0
    assert result.timing.tokens_per_second > 0
    await client.aclose()


@pytest.mark.asyncio
async def test_ollama_provider_stream_mock_transport() -> None:
    """TC-S01-HP-07: OllamaProvider stream yields tokens from NDJSON lines."""
    ndjson_lines = [
        json.dumps({"response": "The ", "done": False}),
        json.dumps({"response": "quick ", "done": False}),
        json.dumps({"response": "fox", "done": True}),
    ]
    stream_content = "\n".join(ndjson_lines).encode("utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/generate"
        body = json.loads(request.read())
        assert body["stream"] is True
        return httpx.Response(status_code=200, content=stream_content)

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client)

    tokens = []
    async for chunk in provider.stream(GenerationRequest(prompt="Test stream")):
        tokens.append(chunk)

    assert "".join(tokens) == "The quick fox"
    assert len(tokens) == 3
    await client.aclose()


@pytest.mark.asyncio
async def test_ollama_provider_health_mock_transport() -> None:
    """TC-S01-HP-08: OllamaProvider health checks model in /api/tags."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=200,
            json={
                "models": [
                    {"name": "nchapman/dolphin3.0-qwen2.5:3b"},
                    {"name": "llama3:latest"},
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client, model_name="nchapman/dolphin3.0-qwen2.5:3b")

    health = await provider.health()
    assert health.healthy is True
    assert "Target model present" in (health.message or "")
    await client.aclose()


@pytest.mark.asyncio
async def test_ollama_provider_model_info_mock_transport() -> None:
    """TC-S01-HP-09: OllamaProvider retrieves model info from /api/show."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=200,
            json={
                "details": {
                    "parameter_size": "3.09B",
                    "quantization_level": "Q4_K_M",
                    "family": "qwen2",
                },
                "model_info": {
                    "qwen2.context_length": 32768,
                },
            },
        )

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client)

    info = await provider.model_info()
    assert info.parameter_size == "3.09B"
    assert info.quantization == "Q4_K_M"
    assert info.family == "qwen2"
    assert info.context_length == 32768
    await client.aclose()


@pytest.mark.asyncio
async def test_ollama_provider_transient_5xx_retry_recovery() -> None:
    """TC-S01-NP-04: OllamaProvider retries on transient 503 and succeeds on 3rd attempt."""
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            return httpx.Response(status_code=503, text="Service Unavailable")
        return httpx.Response(
            status_code=200,
            json={"response": "Recovered!", "done": True},
        )

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client, max_retries=3, initial_backoff_s=0.01)

    result = await provider.generate(GenerationRequest(prompt="Retry test"))
    assert result.text == "Recovered!"
    assert call_count == 3
    await client.aclose()


@pytest.mark.asyncio
async def test_ollama_provider_exhausted_retries_raises_error() -> None:
    """TC-S01-NP-05: OllamaProvider raises ModelProviderError after exceeding max retries."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code=500, json={"error": "Internal GPU error"})

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client, max_retries=2, initial_backoff_s=0.01)

    with pytest.raises(ModelProviderError) as exc_info:
        await provider.generate(GenerationRequest(prompt="Fail test"))

    assert exc_info.value.status_code == 500
    assert "Internal GPU error" in exc_info.value.message
    await client.aclose()


@pytest.mark.asyncio
async def test_ollama_provider_404_raises_configuration_error() -> None:
    """TC-S01-NP-02: 404 from Ollama raises ModelConfigurationError."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code=404, json={"error": "model 'unknown' not found"})

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client, max_retries=1)

    with pytest.raises(ModelConfigurationError):
        await provider.generate(GenerationRequest(prompt="Test"))
    await client.aclose()


@pytest.mark.asyncio
async def test_ollama_provider_timeout_handling() -> None:
    """TC-S01-NP-03: TimeoutException is converted to ModelTimeoutError."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Read timed out")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client, max_retries=1, timeout_seconds=1.0)

    with pytest.raises(ModelTimeoutError) as exc_info:
        await provider.generate(GenerationRequest(prompt="Timeout test"))

    assert exc_info.value.code == "MODEL_TIMEOUT_ERROR"
    assert exc_info.value.status_code == 504
    await client.aclose()


@pytest.mark.asyncio
async def test_ollama_provider_connection_error_handling() -> None:
    """TC-S01-NP-02: ConnectError is converted to ModelConnectionError."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client, max_retries=1)

    with pytest.raises(ModelConnectionError) as exc_info:
        await provider.generate(GenerationRequest(prompt="Connection test"))

    assert exc_info.value.code == "MODEL_CONNECTION_ERROR"
    assert exc_info.value.status_code == 503
    await client.aclose()


@pytest.mark.asyncio
async def test_ollama_provider_stream_cancellation() -> None:
    """TC-S01-BC-01: Async task cancellation mid-stream cleanly propagates CancelledError."""
    streaming_started = asyncio.Event()

    async def slow_stream_handler(request: httpx.Request) -> httpx.Response:
        async def body_stream() -> AsyncIterator[bytes]:
            streaming_started.set()
            yield json.dumps({"response": "token1", "done": False}).encode("utf-8") + b"\n"
            await asyncio.sleep(5.0)  # Wait to be cancelled
            yield json.dumps({"response": "token2", "done": True}).encode("utf-8") + b"\n"

        return httpx.Response(status_code=200, content=body_stream())

    # We test cancellation using an async generator consumer task
    transport = httpx.MockTransport(slow_stream_handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:11434")
    provider = OllamaProvider(client=client)

    async def consume_stream() -> list[str]:
        received = []
        async for tok in provider.stream(GenerationRequest(prompt="Stream cancel")):
            received.append(tok)
        return received

    task = asyncio.create_task(consume_stream())
    await streaming_started.wait()
    await asyncio.sleep(0.01)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    await client.aclose()


@pytest.mark.asyncio
async def test_async_context_manager_lifecycle() -> None:
    """TC-S01-BC-02: Context manager automatically closes resources."""
    mock = MockProvider()
    async with mock as p:
        assert p.is_closed is False
    assert mock.is_closed is True
