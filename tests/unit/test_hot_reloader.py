"""Unit tests for Zero-Downtime Ollama Hot-Reloader and Modelfile Generator."""

import pytest
import httpx
from unittest.mock import AsyncMock, MagicMock

from nova.training.hot_reloader import ModelfileGenerator, OllamaHotReloader
from nova.training.models import ModelfileConfig, HotReloadResult
from nova.model.mock import MockProvider


def test_modelfile_generator_basic():
    """Test generating a simple Modelfile with base model and parameters."""
    config = ModelfileConfig(
        base_model="nchapman/dolphin3.0-qwen2.5:3b",
        parameters={"temperature": 0.7, "top_p": 0.9},
        system_prompt="You are Nova.",
    )
    content = ModelfileGenerator.generate(config)
    assert "FROM nchapman/dolphin3.0-qwen2.5:3b" in content
    assert 'SYSTEM """You are Nova."""' in content
    assert "PARAMETER temperature 0.7" in content
    assert "PARAMETER top_p 0.9" in content


def test_modelfile_generator_with_adapter():
    """Test Modelfile generation with LoRA adapter path."""
    config = ModelfileConfig(
        base_model="nchapman/dolphin3.0-qwen2.5:3b",
        adapter_path="models/dpo_adapter/candidate_1/adapter_model.safetensors",
    )
    content = ModelfileGenerator.generate(config)
    assert "ADAPTER models/dpo_adapter/candidate_1/adapter_model.safetensors" in content


def test_modelfile_generator_rejects_path_traversal():
    """Test that path traversal tokens are strictly rejected."""
    config = ModelfileConfig(
        base_model="nchapman/dolphin3.0-qwen2.5:3b",
        adapter_path="../etc/passwd",
    )
    with pytest.raises(ValueError, match="Path traversal"):
        ModelfileGenerator.generate(config)


@pytest.mark.asyncio
async def test_hot_reloader_create_model_success():
    """Test asynchronous create_model invocation."""
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_client.post.return_value = mock_resp

    reloader = OllamaHotReloader(client=mock_client)
    res = await reloader.create_model("nova-champion:latest", "FROM base\n")
    assert res is True
    mock_client.post.assert_called_once_with(
        "/api/create",
        json={"name": "nova-champion:latest", "modelfile": "FROM base\n", "stream": False},
    )


@pytest.mark.asyncio
async def test_hot_reloader_warm_up_probe_success():
    """Test successful warm-up probe execution."""
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": "System ready. OK."}
    mock_client.post.return_value = mock_resp

    reloader = OllamaHotReloader(client=mock_client)
    ok, latency_ms, err = await reloader.warm_up_probe("nova-champion:latest")
    assert ok is True
    assert latency_ms >= 0.0
    assert err is None


@pytest.mark.asyncio
async def test_hot_reloader_warm_up_probe_empty_response():
    """Test warm-up probe failure when model returns empty text."""
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": ""}
    mock_client.post.return_value = mock_resp

    reloader = OllamaHotReloader(client=mock_client)
    ok, latency_ms, err = await reloader.warm_up_probe("nova-champion:latest")
    assert ok is False
    assert "empty response" in err


@pytest.mark.asyncio
async def test_hot_reloader_full_flow_updates_provider_and_orchestrator():
    """Test full hot-reload flow with atomic pointer updates."""
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": "Probe OK"}
    mock_client.post.return_value = mock_resp

    provider = MockProvider(model_name="old-model")
    orchestrator = MagicMock()
    orchestrator.provider = provider

    config = ModelfileConfig(base_model="base-3b")
    reloader = OllamaHotReloader(client=mock_client)

    result = await reloader.hot_reload(
        model_tag="nova-champion:v2",
        modelfile_config=config,
        orchestrator=orchestrator,
        provider=provider,
    )

    assert result.success is True
    assert result.model_tag == "nova-champion:v2"
    assert provider.model_name == "nova-champion:v2"
