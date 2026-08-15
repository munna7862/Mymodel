"""Integration tests for OllamaProvider with live Ollama instance and Dolphin 3B model."""

import httpx
import pytest

from nova.model.ollama import OllamaProvider
from nova.model.schemas import GenerationRequest


async def is_ollama_online(base_url: str = "http://127.0.0.1:11434") -> bool:
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{base_url}/api/tags")
            return resp.status_code == 200
    except Exception:
        return False


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.hardware
async def test_live_ollama_health() -> None:
    """TC-S01-HP-10: Test live Ollama health check."""
    if not await is_ollama_online():
        pytest.skip("Ollama daemon is not running on 127.0.0.1:11434.")

    provider = OllamaProvider()
    try:
        health = await provider.health()
        assert health.healthy is True
        assert health.provider_name == "OllamaProvider"
        assert health.latency_ms is not None
        assert health.latency_ms > 0
    finally:
        await provider.close()


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.hardware
async def test_live_ollama_model_info() -> None:
    """TC-S01-HP-10: Test live Ollama model info introspection."""
    if not await is_ollama_online():
        pytest.skip("Ollama daemon is not running on 127.0.0.1:11434.")

    provider = OllamaProvider()
    try:
        info = await provider.model_info()
        assert info.model_name == "nchapman/dolphin3.0-qwen2.5:3b"
        assert info.parameter_size is not None
        assert info.quantization is not None
    finally:
        await provider.close()


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.hardware
async def test_live_ollama_generate_smoke() -> None:
    """TC-S01-HP-10: Smoke test live generate on Dolphin 3B model."""
    if not await is_ollama_online():
        pytest.skip("Ollama daemon is not running on 127.0.0.1:11434.")

    provider = OllamaProvider()
    try:
        req = GenerationRequest(
            prompt="Respond in exactly one word: pong.",
            max_tokens=30,
            temperature=0.1,
        )
        result = await provider.generate(req)
        assert result.text.strip() != ""
        assert result.usage.prompt_tokens > 0
        assert result.usage.completion_tokens > 0
        assert result.timing.total_duration_ms > 0
    finally:
        await provider.close()


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.hardware
async def test_live_ollama_stream_smoke() -> None:
    """TC-S01-HP-10: Smoke test live streaming on Dolphin 3B model."""
    if not await is_ollama_online():
        pytest.skip("Ollama daemon is not running on 127.0.0.1:11434.")

    provider = OllamaProvider()
    try:
        req = GenerationRequest(
            prompt="Count from 1 to 5.",
            max_tokens=30,
            temperature=0.1,
        )
        chunks = []
        async for chunk in provider.stream(req):
            chunks.append(chunk)

        assert len(chunks) > 0
        full_text = "".join(chunks)
        assert len(full_text.strip()) > 0
    finally:
        await provider.close()
