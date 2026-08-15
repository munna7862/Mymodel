"""Integration tests for Scheduler & Resource Governor Pipeline.

Sprint 14: Phase 9 (Autonomous Idle Training)
Tests full lifecycle orchestration, real YAML config parsing, and flapping wave mitigation.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple
from unittest.mock import MagicMock

import pytest

from nova.scheduler.idle_detector import IdleDetector, UserActivityState
from nova.scheduler.resource_manager import (
    BlockReason,
    HardwareTelemetryCollector,
    ResourceGovernor,
    ResourceState,
)


class MockVirtualMemory(NamedTuple):
    total: int
    available: int
    percent: float


class MockBatterySensor(NamedTuple):
    power_plugged: bool
    percent: float


def test_scheduler_yaml_loading_and_governance(tmp_path):
    """Verify loading and instantiating governor directly from config/scheduler.yaml."""
    yaml_path = Path("config/scheduler.yaml")
    assert yaml_path.exists(), "config/scheduler.yaml must exist in workspace root"

    governor = ResourceGovernor.from_yaml(yaml_path)
    assert governor.policy.require_ac is True
    assert governor.policy.battery_min_percent == 50.0
    assert governor.policy.battery_pause_percent == 45.0
    assert governor.policy.gpu_temp_max_celsius == 78.0
    assert governor.policy.gpu_temp_resume_celsius == 73.0
    assert governor.policy.free_ram_min_gb == 4.0
    assert governor.policy.free_ram_pause_gb == 3.5
    assert governor.idle_detector.config.idle_threshold_seconds == 1200.0
    assert governor.idle_detector.config.pending_threshold_seconds == 60.0


def test_full_lifecycle_state_transitions():
    """Simulates an entire user workflow over time:

    1. User active on workstation (inactivity = 10s) -> Governor: ACTIVE, ineligible.
    2. User steps away (inactivity = 120s) -> Governor: IDLE_PENDING, ineligible.
    3. User idle threshold reached (inactivity = 1250s) -> Governor: READY, eligible to start job.
    4. Background job starts running. GPU heats up to 80°C -> Governor: BLOCKED, should_pause=True.
    5. Job pauses. GPU cools to 75°C (in cooling band) -> Governor: BLOCKED (hysteresis), cannot resume yet.
    6. GPU cools down to 70°C (<= 73°C) -> Governor: READY, resumes cleanly.
    7. User returns and moves mouse (inactivity = 0s) -> Governor: ACTIVE, preempts immediately.
    """
    inactivity_holder = [10.0]
    gpu_temp_holder = [60.0]

    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(
        total=16 * (1024 ** 3),
        available=8 * (1024 ** 3),
        percent=50.0,
    )
    mock_psutil.sensors_battery.return_value = MockBatterySensor(
        power_plugged=True,
        percent=90.0,
    )
    mock_psutil.cpu_percent.return_value = 15.0

    idle_detector = IdleDetector(probe=lambda: inactivity_holder[0])
    telemetry = HardwareTelemetryCollector(
        psutil_mock=mock_psutil,
        gpu_probe=lambda: (gpu_temp_holder[0], 4.0, 6.0),
    )
    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=telemetry)

    # 1. User Active
    d1 = governor.evaluate(current_job_running=False)
    assert d1.state == ResourceState.ACTIVE
    assert d1.is_eligible is False
    assert BlockReason.USER_ACTIVE.value in d1.reasons

    # 2. Idle Pending (120s)
    inactivity_holder[0] = 120.0
    d2 = governor.evaluate(current_job_running=False)
    assert d2.state == ResourceState.IDLE_PENDING
    assert d2.is_eligible is False
    assert BlockReason.IDLE_PENDING.value in d2.reasons

    # 3. Idle Confirmed (1250s) -> READY to start
    inactivity_holder[0] = 1250.0
    d3 = governor.evaluate(current_job_running=False)
    assert d3.state == ResourceState.READY
    assert d3.is_eligible is True
    assert governor.is_ready_to_start() is True

    # 4. Job starts and runs -> GPU heats up to 80°C (> 78°C limit)
    gpu_temp_holder[0] = 80.0
    d4 = governor.evaluate(current_job_running=True)
    assert d4.state == ResourceState.BLOCKED
    assert d4.should_pause is True
    should_pause, reasons = governor.should_pause_running_job()
    assert should_pause is True
    assert BlockReason.GPU_TEMPERATURE_EXCEEDED.value in reasons

    # 5. Job pauses -> GPU cools to 75°C (in hysteresis band between 73°C and 78°C)
    gpu_temp_holder[0] = 75.0
    d5 = governor.evaluate(current_job_running=False)
    assert d5.state == ResourceState.BLOCKED
    assert d5.is_eligible is False
    assert BlockReason.GPU_COOLING_DOWN_HYSTERESIS.value in d5.reasons

    # 6. GPU cools to 70°C (<= 73°C resume threshold) -> READY
    gpu_temp_holder[0] = 70.0
    d6 = governor.evaluate(current_job_running=False)
    assert d6.state == ResourceState.READY
    assert d6.is_eligible is True
    assert governor.is_ready_to_start() is True

    # 7. User returns -> Moves mouse (inactivity = 0s)
    inactivity_holder[0] = 0.0
    d7 = governor.evaluate(current_job_running=True)
    assert d7.state == ResourceState.ACTIVE
    assert d7.should_pause is True
    assert BlockReason.USER_ACTIVE.value in d7.reasons


def test_flapping_thermal_waveform_hysteresis():
    """Simulates a noisy/flapping thermal waveform:

    Profile: [70, 75, 78.5, 76.0, 74.0, 72.0, 74.5, 77.0, 79.0, 72.0]
    Verifies that state transitions are minimal and robust against flapping.
    """
    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(total=16 * (1024 ** 3), available=8 * (1024 ** 3), percent=50.0)
    mock_psutil.sensors_battery.return_value = MockBatterySensor(power_plugged=True, percent=90.0)
    mock_psutil.cpu_percent.return_value = 15.0

    current_temp = [70.0]
    idle_detector = IdleDetector(probe=lambda: 1500.0)  # Always idle
    telemetry = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=lambda: (current_temp[0], 4.0, 6.0))
    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=telemetry)

    waveform = [
        (70.0, False, True, ResourceState.READY),      # Initial start allowed
        (75.0, True, True, ResourceState.READY),       # Running at 75°C (no pause)
        (78.5, True, False, ResourceState.BLOCKED),    # 78.5°C -> Pause triggered!
        (76.0, False, False, ResourceState.BLOCKED),   # Paused at 76°C -> No resume (hysteresis)
        (74.0, False, False, ResourceState.BLOCKED),   # Paused at 74°C -> No resume (> 73°C)
        (72.0, False, True, ResourceState.READY),      # 72.0°C <= 73°C -> Resumed!
        (74.5, True, True, ResourceState.READY),       # Running at 74.5°C -> Continues running
        (77.0, True, True, ResourceState.READY),       # Running at 77.0°C <= 78.0°C -> Continues running
        (79.0, True, False, ResourceState.BLOCKED),    # 79.0°C -> Pause triggered!
        (72.0, False, True, ResourceState.READY),      # Cools to 72.0°C -> Resumed cleanly!
    ]

    for temp, is_running, expected_eligible, expected_state in waveform:
        current_temp[0] = temp
        dec = governor.evaluate(current_job_running=is_running)
        assert dec.state == expected_state, f"Failed at temp {temp}°C (running={is_running})"
        assert dec.is_eligible == expected_eligible, f"Eligibility failed at temp {temp}°C"
