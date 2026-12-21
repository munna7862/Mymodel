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


def test_optional_ac_still_respects_battery_policy(monkeypatch):
    from nova.scheduler.resource_manager import HardwareSnapshot, ResourcePolicyConfig

    policy = ResourcePolicyConfig(require_ac=False)
    governor = ResourceGovernor(policy_config=policy)
    monkeypatch.setattr(governor.idle_detector, "get_inactivity_seconds", lambda: 7200)
    snapshot = HardwareSnapshot(power_status_known=False, ac_connected=False, free_ram_gb=16)
    monkeypatch.setattr(governor.telemetry, "collect", lambda **kwargs: snapshot)
    assert not governor.evaluate().is_eligible
    assert governor.evaluate(current_job_running=True).should_pause
    policy.battery_pause_percent = 0
    assert governor.evaluate(current_job_running=True).is_eligible
    assert not governor.evaluate().is_eligible
    policy.battery_min_percent = 0
    assert governor.evaluate().is_eligible
