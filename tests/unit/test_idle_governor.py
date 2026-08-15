"""Unit tests for Idle Detector, Hardware Telemetry & Resource Governor.

Sprint 14: Phase 9 (Autonomous Idle Training)
Tests user inactivity detection, telemetry collection, priority states, and hysteresis.
"""

from __future__ import annotations

from typing import NamedTuple, Optional
from unittest.mock import MagicMock, patch

import pytest

from nova.scheduler.idle_detector import (
    IdleDetector,
    IdleDetectorConfig,
    UserActivityState,
    WindowsInputProbe,
)
from nova.scheduler.resource_manager import (
    BlockReason,
    HardwareSnapshot,
    HardwareTelemetryCollector,
    ResourceDecision,
    ResourceGovernor,
    ResourcePolicyConfig,
    ResourceState,
)


# ==============================================================================
# Category A: User Inactivity Detector & State Machine
# ==============================================================================


def test_idle_detector_default_config():
    """Verify default idle detector configuration (20m idle, 1m pending)."""
    config = IdleDetectorConfig()
    assert config.idle_threshold_seconds == 1200.0
    assert config.pending_threshold_seconds == 60.0
    assert config.poll_interval_seconds == 5.0


def test_idle_detector_active_state():
    """Verify state is ACTIVE when inactivity is below pending threshold."""
    probe = MagicMock(return_value=15.0)
    detector = IdleDetector(
        config=IdleDetectorConfig(idle_threshold_seconds=1200.0, pending_threshold_seconds=60.0),
        probe=probe,
    )
    assert detector.get_inactivity_seconds() == 15.0
    assert detector.evaluate_state() == UserActivityState.ACTIVE
    assert detector.is_active() is True
    assert detector.is_pending() is False
    assert detector.is_idle() is False


def test_idle_detector_pending_state():
    """Verify state is IDLE_PENDING when inactivity is between pending and idle thresholds."""
    probe = MagicMock(return_value=300.0)
    detector = IdleDetector(
        config=IdleDetectorConfig(idle_threshold_seconds=1200.0, pending_threshold_seconds=60.0),
        probe=probe,
    )
    assert detector.get_inactivity_seconds() == 300.0
    assert detector.evaluate_state() == UserActivityState.IDLE_PENDING
    assert detector.is_active() is False
    assert detector.is_pending() is True
    assert detector.is_idle() is False


def test_idle_detector_confirmed_state():
    """Verify state is IDLE_CONFIRMED when inactivity meets or exceeds idle threshold."""
    probe = MagicMock(return_value=1250.0)
    detector = IdleDetector(
        config=IdleDetectorConfig(idle_threshold_seconds=1200.0, pending_threshold_seconds=60.0),
        probe=probe,
    )
    assert detector.get_inactivity_seconds() == 1250.0
    assert detector.evaluate_state() == UserActivityState.IDLE_CONFIRMED
    assert detector.is_active() is False
    assert detector.is_pending() is False
    assert detector.is_idle() is True


def test_idle_detector_user_preemption_reset():
    """Verify state machine immediately resets to ACTIVE upon user input."""
    # Step 1: Confirmed idle
    inactivity_holder = [1300.0]
    probe = lambda: inactivity_holder[0]
    detector = IdleDetector(
        config=IdleDetectorConfig(idle_threshold_seconds=1200.0, pending_threshold_seconds=60.0),
        probe=probe,
    )
    assert detector.evaluate_state() == UserActivityState.IDLE_CONFIRMED

    # Step 2: User moves mouse (inactivity resets to 0.5s)
    inactivity_holder[0] = 0.5
    assert detector.evaluate_state() == UserActivityState.ACTIVE
    assert detector.is_idle() is False

    # Step 3: Explicit reset
    detector.reset()
    assert detector.is_active() is True


def test_idle_detector_probe_error_fallback():
    """Verify that a failing probe safely returns 0.0s inactivity and ACTIVE state."""
    probe = MagicMock(side_effect=RuntimeError("OS input probe failed"))
    detector = IdleDetector(probe=probe)
    assert detector.get_inactivity_seconds() == 0.0
    assert detector.evaluate_state() == UserActivityState.ACTIVE


def test_windows_input_probe_non_windows_fallback():
    """Verify WindowsInputProbe returns 0.0 on non-windows platform or uninitialized ctypes."""
    with patch("platform.system", return_value="Linux"):
        probe = WindowsInputProbe()
        assert probe() == 0.0


# ==============================================================================
# Category B: Hardware Telemetry Collector
# ==============================================================================


class MockVirtualMemory(NamedTuple):
    total: int
    available: int
    percent: float


class MockBatterySensor(NamedTuple):
    power_plugged: bool
    percent: float


def test_hardware_telemetry_collection_with_battery_and_gpu():
    """Verify hardware telemetry collection maps memory, battery, CPU, and GPU accurately."""
    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(
        total=16 * (1024 ** 3),
        available=8 * (1024 ** 3),
        percent=50.0,
    )
    mock_psutil.sensors_battery.return_value = MockBatterySensor(
        power_plugged=True,
        percent=85.5,
    )
    mock_psutil.cpu_percent.return_value = 18.2

    mock_gpu_probe = MagicMock(return_value=(65.0, 4.2, 6.0))

    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=mock_gpu_probe)
    snapshot = collector.collect(idle_seconds=1300.0, activity_state=UserActivityState.IDLE_CONFIRMED)

    assert snapshot.ac_connected is True
    assert snapshot.has_battery is True
    assert snapshot.battery_percent == 85.5
    assert snapshot.free_ram_gb == pytest.approx(8.0, rel=1e-2)
    assert snapshot.total_ram_gb == pytest.approx(16.0, rel=1e-2)
    assert snapshot.ram_percent == 50.0
    assert snapshot.cpu_percent == 18.2
    assert snapshot.gpu_available is True
    assert snapshot.gpu_temp_celsius == 65.0
    assert snapshot.gpu_vram_free_gb == 4.2
    assert snapshot.gpu_vram_total_gb == 6.0
    assert snapshot.idle_seconds == 1300.0
    assert snapshot.user_activity_state == UserActivityState.IDLE_CONFIRMED


def test_hardware_telemetry_desktop_no_battery():
    """Verify desktop computers without battery sensor default to AC plugged in and 100% battery."""
    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(
        total=32 * (1024 ** 3),
        available=20 * (1024 ** 3),
        percent=37.5,
    )
    mock_psutil.sensors_battery.return_value = None  # Desktop PC
    mock_psutil.cpu_percent.return_value = 10.0

    mock_gpu_probe = MagicMock(return_value=(None, None, None))

    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=mock_gpu_probe)
    snapshot = collector.collect(idle_seconds=1500.0, activity_state=UserActivityState.IDLE_CONFIRMED)

    assert snapshot.ac_connected is True
    assert snapshot.has_battery is False
    assert snapshot.battery_percent == 100.0
    assert snapshot.gpu_available is False
    assert snapshot.gpu_temp_celsius is None


# ==============================================================================
# Category C: Resource Governor & Priority Policy Evaluation
# ==============================================================================


@pytest.fixture
def green_telemetry():
    """Returns a mock collector configured with all green / nominal metrics."""
    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(
        total=16 * (1024 ** 3),
        available=6 * (1024 ** 3),  # 6GB free RAM >= 4GB
        percent=62.5,
    )
    mock_psutil.sensors_battery.return_value = MockBatterySensor(
        power_plugged=True,          # AC connected
        percent=90.0,                # 90% >= 50%
    )
    mock_psutil.cpu_percent.return_value = 20.0  # 20% <= 75%

    # GPU: 62°C <= 73°C, 3.5GB free VRAM >= 1.5GB
    mock_gpu_probe = MagicMock(return_value=(62.0, 3.5, 6.0))
    return HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=mock_gpu_probe)


def test_resource_governor_ready_when_all_green(green_telemetry):
    """Verify governor evaluates to READY when user is idle and all hardware metrics are green."""
    idle_detector = IdleDetector(probe=lambda: 1300.0)  # > 1200s
    governor = ResourceGovernor(
        idle_detector=idle_detector,
        telemetry_collector=green_telemetry,
    )

    decision = governor.evaluate(current_job_running=False)
    assert decision.state == ResourceState.READY
    assert decision.is_eligible is True
    assert decision.should_pause is False
    assert decision.reasons == []
    assert governor.is_ready_to_start() is True


def test_resource_governor_user_active_preemption(green_telemetry):
    """Verify user interaction outranks all background tasks (state=ACTIVE, is_eligible=False)."""
    idle_detector = IdleDetector(probe=lambda: 10.0)  # Active user
    governor = ResourceGovernor(
        idle_detector=idle_detector,
        telemetry_collector=green_telemetry,
    )

    decision = governor.evaluate(current_job_running=False)
    assert decision.state == ResourceState.ACTIVE
    assert decision.is_eligible is False
    assert BlockReason.USER_ACTIVE.value in decision.reasons
    assert governor.is_ready_to_start() is False

    # Also verify if job was running, it is instructed to pause immediately
    pause_decision = governor.evaluate(current_job_running=True)
    assert pause_decision.should_pause is True


def test_resource_governor_idle_pending_state(green_telemetry):
    """Verify inactivity in pending range results in IDLE_PENDING and ineligible state."""
    idle_detector = IdleDetector(probe=lambda: 300.0)  # 5m (Pending)
    governor = ResourceGovernor(
        idle_detector=idle_detector,
        telemetry_collector=green_telemetry,
    )

    decision = governor.evaluate(current_job_running=False)
    assert decision.state == ResourceState.IDLE_PENDING
    assert decision.is_eligible is False
    assert BlockReason.IDLE_PENDING.value in decision.reasons


def test_resource_governor_ac_power_disconnected():
    """Verify missing AC power blocks background execution when require_ac is True."""
    idle_detector = IdleDetector(probe=lambda: 1300.0)

    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(total=16 * (1024 ** 3), available=8 * (1024 ** 3), percent=50.0)
    mock_psutil.sensors_battery.return_value = MockBatterySensor(power_plugged=False, percent=80.0)  # On battery!
    mock_psutil.cpu_percent.return_value = 15.0
    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=lambda: (60.0, 3.0, 6.0))

    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=collector)
    decision = governor.evaluate(current_job_running=False)

    assert decision.state == ResourceState.BLOCKED
    assert decision.is_eligible is False
    assert BlockReason.AC_POWER_DISCONNECTED.value in decision.reasons


def test_resource_governor_battery_low():
    """Verify battery below 50% blocks starting new jobs."""
    idle_detector = IdleDetector(probe=lambda: 1300.0)

    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(total=16 * (1024 ** 3), available=8 * (1024 ** 3), percent=50.0)
    mock_psutil.sensors_battery.return_value = MockBatterySensor(power_plugged=True, percent=40.0)  # < 45% pause / < 50% min
    mock_psutil.cpu_percent.return_value = 15.0
    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=lambda: (60.0, 3.0, 6.0))

    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=collector)
    decision = governor.evaluate(current_job_running=False)

    assert decision.state == ResourceState.BLOCKED
    assert BlockReason.BATTERY_BELOW_MINIMUM.value in decision.reasons


def test_resource_governor_free_ram_insufficient():
    """Verify free RAM below 4.0 GB blocks starting."""
    idle_detector = IdleDetector(probe=lambda: 1300.0)

    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(
        total=16 * (1024 ** 3),
        available=int(2.5 * (1024 ** 3)),  # 2.5GB < 3.5GB pause / < 4.0GB min
        percent=84.0,
    )
    mock_psutil.sensors_battery.return_value = MockBatterySensor(power_plugged=True, percent=90.0)
    mock_psutil.cpu_percent.return_value = 15.0
    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=lambda: (60.0, 3.0, 6.0))

    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=collector)
    decision = governor.evaluate(current_job_running=False)

    assert decision.state == ResourceState.BLOCKED
    assert BlockReason.INSUFFICIENT_FREE_RAM.value in decision.reasons


def test_resource_governor_gpu_temp_exceeded():
    """Verify GPU temperature above 78°C blocks background execution."""
    idle_detector = IdleDetector(probe=lambda: 1300.0)

    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(total=16 * (1024 ** 3), available=8 * (1024 ** 3), percent=50.0)
    mock_psutil.sensors_battery.return_value = MockBatterySensor(power_plugged=True, percent=90.0)
    mock_psutil.cpu_percent.return_value = 15.0
    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=lambda: (82.0, 3.0, 6.0))  # 82°C > 78°C

    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=collector)
    decision = governor.evaluate(current_job_running=False)

    assert decision.state == ResourceState.BLOCKED
    assert BlockReason.GPU_TEMPERATURE_EXCEEDED.value in decision.reasons


def test_resource_governor_multiple_blocked_reasons():
    """Verify multiple simultaneous policy violations are all captured in decision reasons."""
    idle_detector = IdleDetector(probe=lambda: 1300.0)

    mock_psutil = MagicMock()
    # Low RAM (2.0GB)
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(total=16 * (1024 ** 3), available=int(2.0 * (1024 ** 3)), percent=87.5)
    # Disconnected AC and 30% battery
    mock_psutil.sensors_battery.return_value = MockBatterySensor(power_plugged=False, percent=30.0)
    mock_psutil.cpu_percent.return_value = 92.0  # High CPU
    # GPU Overheat (84°C) & Low VRAM (0.5GB)
    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=lambda: (84.0, 0.5, 6.0))

    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=collector)
    decision = governor.evaluate(current_job_running=False)

    assert decision.state == ResourceState.BLOCKED
    assert BlockReason.AC_POWER_DISCONNECTED.value in decision.reasons
    assert BlockReason.BATTERY_BELOW_MINIMUM.value in decision.reasons
    assert BlockReason.GPU_TEMPERATURE_EXCEEDED.value in decision.reasons
    assert BlockReason.INSUFFICIENT_FREE_RAM.value in decision.reasons
    assert BlockReason.INSUFFICIENT_GPU_VRAM.value in decision.reasons
    assert BlockReason.CPU_UTILIZATION_EXCEEDED.value in decision.reasons


# ==============================================================================
# Category D: Hysteresis & Anti-Oscillation Policies
# ==============================================================================


def test_thermal_hysteresis_running_vs_resuming():
    """Verify thermal hysteresis prevents flapping between 73°C and 78°C:

    - Running job at 76°C continues running (<= 78°C pause ceiling).
    - Running job at 79°C is paused (> 78°C pause ceiling).
    - Stopped/paused job at 76°C CANNOT start/resume (> 73°C resume ceiling).
    - Stopped/paused job at 72°C resumes cleanly (<= 73°C resume ceiling).
    """
    idle_detector = IdleDetector(probe=lambda: 1300.0)
    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(total=16 * (1024 ** 3), available=8 * (1024 ** 3), percent=50.0)
    mock_psutil.sensors_battery.return_value = MockBatterySensor(power_plugged=True, percent=90.0)
    mock_psutil.cpu_percent.return_value = 20.0

    gpu_temp_holder = [76.0]
    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=lambda: (gpu_temp_holder[0], 3.0, 6.0))
    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=collector)

    # 1. Job currently running at 76°C -> should NOT pause
    running_decision = governor.evaluate(current_job_running=True)
    assert running_decision.should_pause is False
    assert running_decision.is_eligible is True
    assert running_decision.state == ResourceState.READY

    # 2. Temperature spikes to 79°C -> running job MUST pause
    gpu_temp_holder[0] = 79.0
    spike_decision = governor.evaluate(current_job_running=True)
    assert spike_decision.should_pause is True
    assert spike_decision.is_eligible is False
    assert spike_decision.state == ResourceState.BLOCKED
    assert BlockReason.GPU_TEMPERATURE_EXCEEDED.value in spike_decision.reasons

    # 3. Temperature cools down to 76°C (between 73°C and 78°C) -> stopped job CANNOT start yet
    gpu_temp_holder[0] = 76.0
    cooling_decision = governor.evaluate(current_job_running=False)
    assert cooling_decision.is_eligible is False
    assert cooling_decision.state == ResourceState.BLOCKED
    assert BlockReason.GPU_COOLING_DOWN_HYSTERESIS.value in cooling_decision.reasons

    # 4. Temperature cools down to 72°C (<= 73°C) -> stopped job can now resume!
    gpu_temp_holder[0] = 72.0
    resume_decision = governor.evaluate(current_job_running=False)
    assert resume_decision.is_eligible is True
    assert resume_decision.state == ResourceState.READY
    assert resume_decision.reasons == []


def test_battery_hysteresis_running_vs_resuming():
    """Verify battery hysteresis (45% pause, 50% resume):

    - Running job at 48% continues running (>= 45%).
    - Running job at 44% pauses (< 45%).
    - Stopped job at 48% cannot start yet (hysteresis band).
    - Stopped job at 52% starts cleanly.
    """
    idle_detector = IdleDetector(probe=lambda: 1300.0)
    mock_psutil = MagicMock()
    mock_psutil.virtual_memory.return_value = MockVirtualMemory(total=16 * (1024 ** 3), available=8 * (1024 ** 3), percent=50.0)
    mock_psutil.cpu_percent.return_value = 20.0

    battery_holder = [48.0]
    mock_psutil.sensors_battery = lambda: MockBatterySensor(power_plugged=True, percent=battery_holder[0])
    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=lambda: (60.0, 3.0, 6.0))
    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=collector)

    # Running at 48% (>= 45%) -> no pause
    assert governor.evaluate(current_job_running=True).should_pause is False

    # Drops to 44% -> pause
    battery_holder[0] = 44.0
    pause_dec = governor.evaluate(current_job_running=True)
    assert pause_dec.should_pause is True
    assert BlockReason.BATTERY_BELOW_PAUSE.value in pause_dec.reasons

    # Charges to 48% -> stopped job cannot start yet
    battery_holder[0] = 48.0
    charge_dec = governor.evaluate(current_job_running=False)
    assert charge_dec.is_eligible is False
    assert BlockReason.BATTERY_CHARGING_HYSTERESIS.value in charge_dec.reasons

    # Charges to 52% -> can start
    battery_holder[0] = 52.0
    assert governor.evaluate(current_job_running=False).is_eligible is True


def test_ram_hysteresis_running_vs_resuming():
    """Verify RAM hysteresis (3.5 GB pause, 4.0 GB resume)."""
    idle_detector = IdleDetector(probe=lambda: 1300.0)
    mock_psutil = MagicMock()
    mock_psutil.sensors_battery.return_value = MockBatterySensor(power_plugged=True, percent=90.0)
    mock_psutil.cpu_percent.return_value = 20.0

    ram_avail_holder = [int(3.8 * (1024 ** 3))]  # 3.8 GB
    mock_psutil.virtual_memory = lambda: MockVirtualMemory(total=16 * (1024 ** 3), available=ram_avail_holder[0], percent=76.0)
    collector = HardwareTelemetryCollector(psutil_mock=mock_psutil, gpu_probe=lambda: (60.0, 3.0, 6.0))
    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=collector)

    # Running at 3.8 GB (>= 3.5 GB) -> no pause
    assert governor.evaluate(current_job_running=True).should_pause is False

    # Drops to 3.2 GB (< 3.5 GB) -> pause
    ram_avail_holder[0] = int(3.2 * (1024 ** 3))
    assert governor.evaluate(current_job_running=True).should_pause is True

    # Recovers to 3.8 GB -> stopped job in recovery hysteresis band
    ram_avail_holder[0] = int(3.8 * (1024 ** 3))
    rec_dec = governor.evaluate(current_job_running=False)
    assert rec_dec.is_eligible is False
    assert BlockReason.RAM_RECOVERY_HYSTERESIS.value in rec_dec.reasons

    # Recovers to 4.5 GB (>= 4.0 GB) -> ready
    ram_avail_holder[0] = int(4.5 * (1024 ** 3))
    assert governor.evaluate(current_job_running=False).is_eligible is True


def test_state_change_callback_triggered(green_telemetry):
    """Verify registered callbacks are notified on evaluation."""
    idle_detector = IdleDetector(probe=lambda: 1300.0)
    governor = ResourceGovernor(idle_detector=idle_detector, telemetry_collector=green_telemetry)

    received_decisions: list[ResourceDecision] = []
    governor.register_state_callback(lambda dec: received_decisions.append(dec))

    decision = governor.evaluate()
    assert len(received_decisions) == 1
    assert received_decisions[0].state == decision.state
