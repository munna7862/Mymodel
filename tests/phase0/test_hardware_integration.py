"""
Hardware Integration Tests (Live CUDA, Ollama, and Dolphin 3B Inference)
Marked with @pytest.mark.hardware to separate CI/CPU environments from live GPU runs.
"""

import json
from pathlib import Path
import pytest

from scripts.verify_env import generate_environment_report, inspect_ollama_daemon
from scripts.benchmark_inference import execute_streaming_benchmark_run, get_current_gpu_state


@pytest.mark.hardware
def test_live_cuda_and_gpu_hardware():
    """Verify live RTX 3050 GPU detection and telemetry (TC-ENV-001)."""
    report = generate_environment_report()
    assert report.gpu_telemetry is not None, "Live hardware test requires NVIDIA GPU"
    assert "RTX 3050" in report.gpu_telemetry.gpu_name
    assert report.gpu_telemetry.vram_total_mb >= 5500.0
    assert report.gpu_telemetry.gpu_temperature_c > 0.0


@pytest.mark.hardware
def test_live_ollama_connectivity():
    """Verify live Ollama daemon connectivity on 127.0.0.1:11434 (TC-ENV-002)."""
    info = inspect_ollama_daemon()
    if not info.reachable:
        pytest.skip(f"Ollama daemon is not running on 127.0.0.1:11434 ({info.error_message})")
    assert info.reachable, f"Ollama daemon must be reachable on 127.0.0.1:11434 ({info.error_message})"
    assert info.version is not None


@pytest.mark.hardware
def test_live_dolphin_model_availability():
    """Verify nchapman/dolphin3.0-qwen2.5:3b model presence in live Ollama (TC-MDL-001)."""
    info = inspect_ollama_daemon(target_model="nchapman/dolphin3.0-qwen2.5:3b")
    if not info.reachable:
        pytest.skip("Ollama daemon is not running on 127.0.0.1:11434")
    assert info.target_model_found, "Model nchapman/dolphin3.0-qwen2.5:3b must be pulled and available in Ollama"
    assert info.target_model_digest is not None


@pytest.mark.hardware
def test_live_deterministic_smoke_inference():
    """Verify live deterministic smoke prompt completion (TC-MDL-002)."""
    info = inspect_ollama_daemon(target_model="nchapman/dolphin3.0-qwen2.5:3b")
    if not info.reachable:
        pytest.skip("Ollama daemon is not running on 127.0.0.1:11434")
    meta, ttft_ms, total_ms, response_text = execute_streaming_benchmark_run(
        host="http://127.0.0.1:11434",
        model="nchapman/dolphin3.0-qwen2.5:3b",
        prompt="Respond with exactly 'PONG'",
        num_ctx=2048,
        num_predict=10,
        temperature=0.0,
    )
    assert len(response_text.strip()) > 0, "Model must produce a non-empty response"
    assert ttft_ms > 0.0
    assert total_ms > 0.0
    assert meta.get("eval_count", 0) > 0
