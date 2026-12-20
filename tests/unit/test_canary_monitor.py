"""Unit tests for Live Canary Probe Telemetry & Automated Rollback Engine."""

import pytest
import httpx
from unittest.mock import AsyncMock, MagicMock
from pathlib import Path

from nova.training.canary_monitor import CanaryProbeMonitor
from nova.training.models import CanaryProbeMetrics, RollbackTriggerCondition
from nova.training.model_registry import ModelRegistry, ChampionVersion, ChampionStatus


def test_canary_monitor_summary_calculation():
    """Test telemetry calculation over recorded probe samples."""
    monitor = CanaryProbeMonitor(
        model_tag="nova-champion:latest",
        baseline_latency_ms=100.0,
        latency_spike_threshold_pct=50.0,
    )

    # Add 4 normal probes
    monitor.record_metric(CanaryProbeMetrics(model_tag="nova-champion:latest", ttft_ms=30.0, tokens_per_sec=25.0, total_latency_ms=100.0))
    monitor.record_metric(CanaryProbeMetrics(model_tag="nova-champion:latest", ttft_ms=35.0, tokens_per_sec=24.0, total_latency_ms=110.0))
    monitor.record_metric(CanaryProbeMetrics(model_tag="nova-champion:latest", ttft_ms=32.0, tokens_per_sec=26.0, total_latency_ms=105.0))
    monitor.record_metric(CanaryProbeMetrics(model_tag="nova-champion:latest", ttft_ms=34.0, tokens_per_sec=25.0, total_latency_ms=108.0))

    summary = monitor.get_summary()
    assert summary.total_probes == 4
    assert summary.error_rate == 0.0
    assert summary.status == "healthy"
    assert summary.latency_spike_pct < 50.0

    should_rb, cond, reason = monitor.check_rollback_condition()
    assert should_rb is False


def test_canary_monitor_detects_latency_spike():
    """Test anomaly detection triggering on > 50% latency degradation."""
    monitor = CanaryProbeMonitor(
        model_tag="nova-champion:latest",
        baseline_latency_ms=100.0,
        latency_spike_threshold_pct=50.0,
        min_samples=3,
    )

    # Add 3 severely degraded probes (e.g. 200ms vs 100ms baseline = 100% spike)
    for _ in range(3):
        monitor.record_metric(CanaryProbeMetrics(model_tag="nova-champion:latest", ttft_ms=80.0, tokens_per_sec=10.0, total_latency_ms=200.0))

    summary = monitor.get_summary()
    assert summary.status == "degraded"
    assert summary.latency_spike_pct == 100.0

    should_rb, cond, reason = monitor.check_rollback_condition()
    assert should_rb is True
    assert cond == RollbackTriggerCondition.LATENCY_SPIKE
    assert "latency spike" in reason.lower()


def test_canary_monitor_detects_error_rate_spike():
    """Test anomaly detection triggering on high error rate."""
    monitor = CanaryProbeMonitor(
        model_tag="nova-champion:latest",
        error_threshold_rate=0.20,
        min_samples=3,
    )

    monitor.record_metric(CanaryProbeMetrics(model_tag="nova-champion:latest", ttft_ms=0.0, tokens_per_sec=0.0, total_latency_ms=100.0, error_occurred=True, error_message="500 Internal Error"))
    monitor.record_metric(CanaryProbeMetrics(model_tag="nova-champion:latest", ttft_ms=0.0, tokens_per_sec=0.0, total_latency_ms=100.0, error_occurred=True, error_message="500 Internal Error"))
    monitor.record_metric(CanaryProbeMetrics(model_tag="nova-champion:latest", ttft_ms=30.0, tokens_per_sec=20.0, total_latency_ms=100.0, error_occurred=False))

    summary = monitor.get_summary()
    assert summary.error_rate > 0.20
    assert summary.status == "degraded"

    should_rb, cond, reason = monitor.check_rollback_condition()
    assert should_rb is True
    assert cond == RollbackTriggerCondition.ERROR_RATE_EXCEEDED


@pytest.mark.asyncio
async def test_canary_evaluate_and_rollback_flow(tmp_path: Path):
    """Test full automated rollback orchestration with ModelRegistry."""
    registry = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champ")

    # Manually register v1 and v2 champions
    v1 = ChampionVersion(version="v1", model_id="candidate_1", base_model_name_or_path="base", overall_score=0.85, status=ChampionStatus.PREVIOUS)
    v2 = ChampionVersion(version="v2", model_id="candidate_2", base_model_name_or_path="base", overall_score=0.90, status=ChampionStatus.ACTIVE, previous_champion_version="v1")

    registry._manifest.versions["v1"] = v1
    registry._manifest.versions["v2"] = v2
    registry._manifest.active_champion_version = "v2"
    registry._save_manifest(registry._manifest)
    registry._update_pointer_file("v2")

    # Canary monitor on degraded v2
    monitor = CanaryProbeMonitor(
        model_tag="nova-champion:v2",
        baseline_latency_ms=100.0,
        latency_spike_threshold_pct=50.0,
        min_samples=3,
    )
    for _ in range(3):
        monitor.record_metric(CanaryProbeMetrics(model_tag="nova-champion:v2", ttft_ms=90.0, tokens_per_sec=8.0, total_latency_ms=220.0))

    alert_called = False
    def on_alert(payload):
        nonlocal alert_called
        alert_called = True

    monitor.alert_callback = on_alert

    rb_result = await monitor.evaluate_and_rollback(registry=registry)
    assert rb_result is not None
    assert rb_result.success is True
    assert rb_result.from_version == "v2"
    assert rb_result.to_version == "v1"
    assert registry.get_active_champion().version == "v1"
    assert alert_called is True
