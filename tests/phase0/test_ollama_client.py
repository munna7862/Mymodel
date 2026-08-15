"""
Unit and Integration Tests for Ollama Client & Model Ingestion (TC-MDL-001 to TC-MDL-004)
"""

import io
import json
import urllib.error
from unittest.mock import MagicMock, patch
import pytest

from scripts.verify_env import inspect_ollama_daemon, OllamaServiceInfo


def test_inspect_ollama_offline():
    """Verify graceful handling when Ollama daemon is offline (TC-ENV-003)."""
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Connection refused")):
        info = inspect_ollama_daemon("http://127.0.0.1:11434")
        assert not info.reachable
        assert not info.target_model_found
        assert info.error_message is not None
        assert "Connection refused" in info.error_message


def test_inspect_ollama_mocked_success():
    """Verify Ollama version, tags, and smoke test resolution with mock responses (TC-MDL-001 & TC-MDL-002)."""
    target_model = "nchapman/dolphin3.0-qwen2.5:3b"

    def mock_urlopen(req, *args, **kwargs):
        url = req.full_url if hasattr(req, "full_url") else req
        mock_resp = MagicMock()
        mock_resp.status = 200

        if "/api/version" in url:
            mock_resp.read.return_value = json.dumps({"version": "0.5.12"}).encode("utf-8")
        elif "/api/tags" in url:
            mock_resp.read.return_value = json.dumps({
                "models": [
                    {
                        "name": target_model,
                        "digest": "sha256:0cb1908c5f44abcdef",
                        "size": 1900000000,
                    }
                ]
            }).encode("utf-8")
        elif "/api/generate" in url:
            mock_resp.read.return_value = json.dumps({
                "model": target_model,
                "response": "PONG",
                "done": True
            }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        return mock_resp

    with patch("urllib.request.urlopen", side_effect=mock_urlopen):
        info = inspect_ollama_daemon("http://127.0.0.1:11434", target_model=target_model)
        assert info.reachable
        assert info.version == "0.5.12"
        assert info.target_model_found
        assert info.target_model_digest == "sha256:0cb1908c5f44abcdef"
        assert info.target_model_size_bytes == 1900000000
        assert info.smoke_test_passed


def test_inspect_ollama_missing_model():
    """Verify handling when target model is not in local tags (TC-MDL-003)."""
    def mock_urlopen(req, *args, **kwargs):
        url = req.full_url if hasattr(req, "full_url") else req
        mock_resp = MagicMock()
        mock_resp.status = 200

        if "/api/version" in url:
            mock_resp.read.return_value = json.dumps({"version": "0.5.12"}).encode("utf-8")
        elif "/api/tags" in url:
            mock_resp.read.return_value = json.dumps({
                "models": [{"name": "some-other-model:latest", "digest": "abc"}]
            }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        return mock_resp

    with patch("urllib.request.urlopen", side_effect=mock_urlopen):
        info = inspect_ollama_daemon("http://127.0.0.1:11434", target_model="nchapman/dolphin3.0-qwen2.5:3b")
        assert info.reachable
        assert not info.target_model_found
        assert not info.smoke_test_passed
