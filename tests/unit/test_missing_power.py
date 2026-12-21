from nova.scheduler.resource_manager import HardwareTelemetryCollector, ResourceGovernor


def test_battery_unavailable_preserves_metrics_and_blocks_ac_jobs(monkeypatch):
    telemetry = HardwareTelemetryCollector()

    def unavailable():
        raise FileNotFoundError

    monkeypatch.setattr(telemetry._psutil, "sensors_battery", unavailable)
    monkeypatch.setattr(telemetry, "_gpu_probe", lambda: (None, None, None))
    assert telemetry.collect().total_ram_gb > 0
    decision = ResourceGovernor(telemetry_collector=telemetry).evaluate()
    assert not decision.is_eligible
    assert "POWER_STATUS_UNKNOWN" in decision.reasons
