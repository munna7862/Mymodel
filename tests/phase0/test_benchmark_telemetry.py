"""
Unit and Integration Tests for Benchmark Telemetry & Statistics (TC-BNCH-001 to TC-BNCH-006)
"""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from scripts.benchmark_inference import (
    BenchmarkSuiteResult,
    IterationTelemetry,
    ProfileSummary,
    calculate_stats,
    export_reports,
)


def test_calculate_stats():
    """Verify statistical calculation function (TC-BNCH-001)."""
    # Empty
    assert calculate_stats([]) == (0.0, 0.0, 0.0, 0.0)

    # Single value
    assert calculate_stats([42.0]) == (42.0, 0.0, 42.0, 42.0)

    # Multiple values
    vals = [10.0, 20.0, 30.0]
    mean, std, min_v, max_v = calculate_stats(vals)
    assert mean == 20.0
    assert std == 10.0
    assert min_v == 10.0
    assert max_v == 30.0


def test_export_reports_generation(tmp_path: Path):
    """Verify JSON and Markdown report export schema (TC-BNCH-006)."""
    suite = BenchmarkSuiteResult(
        timestamp_utc="2026-08-15T04:00:00Z",
        target_model="nchapman/dolphin3.0-qwen2.5:3b",
        model_digest="sha256:0cb1908c5f44",
        gpu_name="NVIDIA GeForce RTX 3050 Laptop GPU",
        driver_version="591.66",
        cuda_version="13.1",
        system_ram_total_gb=16.0,
        cold_start_latency_ms=1250.0,
    )

    iteration_mock = IterationTelemetry(
        iteration=1,
        context_window=2048,
        prompt_tokens=100,
        generated_tokens=200,
        ttft_ms=120.0,
        generation_throughput_tps=35.5,
        prompt_eval_throughput_tps=120.0,
        total_latency_ms=5800.0,
        vram_start_mb=1200.0,
        vram_peak_mb=3200.0,
        vram_end_mb=3100.0,
        gpu_temp_peak_c=52.0,
        ram_used_gb=8.5,
        response_sample="This is a test sample.",
    )

    suite.profiles["baseline_2048"] = ProfileSummary(
        context_window=2048,
        iterations_count=1,
        mean_ttft_ms=120.0,
        std_ttft_ms=0.0,
        min_ttft_ms=120.0,
        max_ttft_ms=120.0,
        mean_throughput_tps=35.5,
        std_throughput_tps=0.0,
        min_throughput_tps=35.5,
        max_throughput_tps=35.5,
        mean_prompt_eval_tps=120.0,
        peak_vram_mb=3200.0,
        peak_temp_c=52.0,
        iterations=[iteration_mock],
    )

    json_p, md_p = export_reports(suite, tmp_path)
    assert json_p.exists()
    assert md_p.exists()

    # Validate JSON content
    with open(json_p, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert data["target_model"] == "nchapman/dolphin3.0-qwen2.5:3b"
    assert "baseline_2048" in data["profiles"]
    assert data["profiles"]["baseline_2048"]["mean_throughput_tps"] == 35.5

    # Validate Markdown content
    with open(md_p, "r", encoding="utf-8") as f:
        md_text = f.read()
    assert "Phase 0 Local Model Inference Benchmark Report" in md_text
    assert "35.5 tokens/sec" in md_text
    assert "3200.0 MB" in md_text
