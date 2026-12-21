"""Nova Resource Manager, Hardware Telemetry & Resource Governor.

Sprint 14: Phase 9 (Autonomous Idle Training)
Story 14.2: Resource Policy & Hysteresis
Story 14.3: Priority State & Decision Engine

Evaluates hardware telemetry (AC power, battery, GPU thermals, RAM, VRAM, CPU)
along with user activity, returning structured decisions with hysteresis to prevent
rapid start/stop oscillation.
"""

from __future__ import annotations

import datetime
import logging
import os
import platform
import subprocess
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import psutil
import yaml
from pydantic import BaseModel, Field

from nova.scheduler.idle_detector import (
    IdleDetector,
    IdleDetectorConfig,
    UserActivityState,
)

logger = logging.getLogger(__name__)


class ResourceState(str, Enum):
    """Structured resource decision states for background tasks."""

    ACTIVE = "ACTIVE"          # User actively using system; background work strictly blocked
    IDLE_PENDING = "IDLE_PENDING"  # System becoming idle, but threshold not yet met
    READY = "READY"            # System is confirmed idle & all hardware policies are satisfied
    BLOCKED = "BLOCKED"        # System is idle but 1+ hardware policies (thermal, power, RAM) violated


class BlockReason(str, Enum):
    """Human-readable, observable blocked condition reasons."""

    USER_ACTIVE = "USER_ACTIVE"
    IDLE_PENDING = "IDLE_PENDING"
    POWER_STATUS_UNKNOWN = "POWER_STATUS_UNKNOWN"
    AC_POWER_DISCONNECTED = "AC_POWER_DISCONNECTED"
    BATTERY_BELOW_MINIMUM = "BATTERY_BELOW_MINIMUM"
    BATTERY_BELOW_PAUSE = "BATTERY_BELOW_PAUSE"
    BATTERY_CHARGING_HYSTERESIS = "BATTERY_CHARGING_HYSTERESIS"
    GPU_TEMPERATURE_EXCEEDED = "GPU_TEMPERATURE_EXCEEDED"
    GPU_COOLING_DOWN_HYSTERESIS = "GPU_COOLING_DOWN_HYSTERESIS"
    INSUFFICIENT_FREE_RAM = "INSUFFICIENT_FREE_RAM"
    RAM_RECOVERY_HYSTERESIS = "RAM_RECOVERY_HYSTERESIS"
    INSUFFICIENT_GPU_VRAM = "INSUFFICIENT_GPU_VRAM"
    VRAM_RECOVERY_HYSTERESIS = "VRAM_RECOVERY_HYSTERESIS"
    CPU_UTILIZATION_EXCEEDED = "CPU_UTILIZATION_EXCEEDED"
    HARDWARE_TELEMETRY_UNAVAILABLE = "HARDWARE_TELEMETRY_UNAVAILABLE"


class ResourcePolicyConfig(BaseModel):
    """Configuration schema for hardware telemetry limits and hysteresis thresholds."""

    require_ac: bool = Field(
        default=True,
        description="Whether AC line power is strictly required to run background training.",
    )
    battery_min_percent: float = Field(
        default=50.0,
        ge=0.0,
        le=100.0,
        description="Minimum battery level required to start/resume background jobs.",
    )
    battery_pause_percent: float = Field(
        default=45.0,
        ge=0.0,
        le=100.0,
        description="Battery level below which running jobs are paused.",
    )
    gpu_temp_max_celsius: float = Field(
        default=78.0,
        ge=30.0,
        le=110.0,
        description="Soft thermal ceiling; background job paused if GPU temperature exceeds this value.",
    )
    gpu_temp_resume_celsius: float = Field(
        default=73.0,
        ge=20.0,
        le=105.0,
        description="Thermal hysteresis resume ceiling; job only resumes when GPU cools down to this level.",
    )
    free_ram_min_gb: float = Field(
        default=4.0,
        ge=0.5,
        description="Minimum free system RAM in GB required to start/resume background jobs.",
    )
    free_ram_pause_gb: float = Field(
        default=3.5,
        ge=0.2,
        description="Free system RAM threshold in GB below which running background jobs are paused.",
    )
    gpu_vram_min_free_gb: float = Field(
        default=1.5,
        ge=0.1,
        description="Minimum free GPU VRAM in GB required to start/resume background jobs.",
    )
    gpu_vram_pause_free_gb: float = Field(
        default=0.8,
        ge=0.05,
        description="Free GPU VRAM threshold in GB below which running background jobs are paused.",
    )
    cpu_max_percent: float = Field(
        default=85.0,
        ge=10.0,
        le=100.0,
        description="CPU utilization ceiling above which background jobs are paused.",
    )
    cpu_resume_percent: float = Field(
        default=75.0,
        ge=5.0,
        le=100.0,
        description="CPU utilization threshold below which background jobs can resume.",
    )
    user_primacy_enabled: bool = Field(
        default=True,
        description="User interaction strictly outranks background training.",
    )
    preempt_on_user_input: bool = Field(
        default=True,
        description="Immediate preemption on user mouse/keyboard input.",
    )


class HardwareSnapshot(BaseModel):
    """Telemetry data snapshot at an evaluation instant."""

    timestamp: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    ac_connected: bool = True
    battery_percent: float = 100.0
    has_battery: bool = False
    power_status_known: bool = True
    free_ram_gb: float = 8.0
    total_ram_gb: float = 16.0
    ram_percent: float = 50.0
    gpu_available: bool = True
    gpu_temp_celsius: Optional[float] = None
    gpu_vram_free_gb: Optional[float] = None
    gpu_vram_total_gb: Optional[float] = None
    cpu_percent: float = 0.0
    idle_seconds: float = 0.0
    user_activity_state: UserActivityState = UserActivityState.ACTIVE


class ResourceDecision(BaseModel):
    """Structured decision contract emitted by the Resource Governor."""

    state: ResourceState
    is_eligible: bool = Field(
        description="True if background job is eligible to start or continue running.",
    )
    should_pause: bool = Field(
        default=False,
        description="True if an actively running background job must be paused.",
    )
    reasons: List[str] = Field(
        default_factory=list,
        description="Observable reasons for BLOCKED or ACTIVE non-eligibility.",
    )
    metrics: Dict[str, Any] = Field(
        default_factory=dict,
        description="Snapshot of evaluated metrics at decision time.",
    )
    timestamp: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())


class HardwareTelemetryCollector:
    """Collects system and GPU hardware telemetry with mock probe support."""

    def __init__(
        self,
        psutil_mock: Optional[Any] = None,
        gpu_probe: Optional[Callable[[], Tuple[Optional[float], Optional[float], Optional[float]]]] = None,
    ) -> None:
        self._psutil = psutil_mock or psutil
        self._gpu_probe = gpu_probe or self._default_gpu_probe

    @staticmethod
    def _default_gpu_probe() -> Tuple[Optional[float], Optional[float], Optional[float]]:
        """Queries GPU temperature, free VRAM (GB), and total VRAM (GB).

        Returns:
            (temp_celsius, vram_free_gb, vram_total_gb) or (None, None, None)
        """
        # Try PyTorch CUDA first if available
        try:
            import torch
            if torch.cuda.is_available():
                total_bytes = torch.cuda.get_device_properties(0).total_memory
                allocated_bytes = torch.cuda.memory_allocated(0)
                reserved_bytes = torch.cuda.memory_reserved(0)
                # Free is estimated from total minus reserved/allocated
                free_bytes = max(0, total_bytes - reserved_bytes)
                vram_total_gb = float(total_bytes) / (1024.0 ** 3)
                vram_free_gb = float(free_bytes) / (1024.0 ** 3)
            else:
                vram_total_gb = None
                vram_free_gb = None
        except Exception:
            vram_total_gb = None
            vram_free_gb = None

        # Query nvidia-smi for temperature and memory if available
        temp_celsius: Optional[float] = None
        try:
            cmd = ["nvidia-smi", "--query-gpu=temperature.gpu,memory.free,memory.total", "--format=csv,noheader,nounits"]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=2.0, check=False)
            if res.returncode == 0 and res.stdout.strip():
                line = res.stdout.strip().split("\n")[0]
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 1 and parts[0].isdigit():
                    temp_celsius = float(parts[0])
                if len(parts) >= 3:
                    if parts[1].isdigit():
                        vram_free_gb = float(parts[1]) / 1024.0
                    if parts[2].isdigit():
                        vram_total_gb = float(parts[2]) / 1024.0
        except Exception as e:
            logger.debug(f"nvidia-smi query unavailable: {e}")

        return temp_celsius, vram_free_gb, vram_total_gb

    def collect(self, idle_seconds: float = 0.0, activity_state: UserActivityState = UserActivityState.ACTIVE) -> HardwareSnapshot:
        """Collects and returns a complete HardwareSnapshot."""
        # System RAM
        vm = self._psutil.virtual_memory()
        free_ram_gb = float(vm.available) / (1024.0 ** 3)
        total_ram_gb = float(vm.total) / (1024.0 ** 3)
        ram_percent = float(vm.percent)

        # Battery / AC
        power_status_known = True
        try:
            battery_sensor = self._psutil.sensors_battery()
        except (OSError, AttributeError, NotImplementedError, psutil.Error):
            power_status_known = False
            battery_sensor = None
        if battery_sensor is not None:
            ac_connected = bool(battery_sensor.power_plugged)
            battery_percent = float(battery_sensor.percent)
            has_battery = True
        else:
            # Desktop machine without battery
            ac_connected = power_status_known
            battery_percent = 100.0
            has_battery = False

        # CPU percent
        cpu_pct = float(self._psutil.cpu_percent(interval=None))

        # GPU metrics
        temp_celsius, vram_free_gb, vram_total_gb = self._gpu_probe()
        gpu_available = (temp_celsius is not None) or (vram_free_gb is not None)

        return HardwareSnapshot(
            ac_connected=ac_connected,
            battery_percent=battery_percent,
            has_battery=has_battery,
            power_status_known=power_status_known,
            free_ram_gb=free_ram_gb,
            total_ram_gb=total_ram_gb,
            ram_percent=ram_percent,
            gpu_available=gpu_available,
            gpu_temp_celsius=temp_celsius,
            gpu_vram_free_gb=vram_free_gb,
            gpu_vram_total_gb=vram_total_gb,
            cpu_percent=cpu_pct,
            idle_seconds=idle_seconds,
            user_activity_state=activity_state,
        )


class ResourceGovernor:
    """Resource Governor and Priority Decision Engine with Hysteresis.

    Enforces user-interaction primacy and evaluates hardware constraints with
    hysteresis to prevent rapid thrashing.
    """

    def __init__(
        self,
        policy_config: Optional[ResourcePolicyConfig] = None,
        idle_config: Optional[IdleDetectorConfig] = None,
        idle_detector: Optional[IdleDetector] = None,
        telemetry_collector: Optional[HardwareTelemetryCollector] = None,
    ) -> None:
        self.policy = policy_config or ResourcePolicyConfig()
        self.idle_detector = idle_detector or IdleDetector(config=idle_config)
        self.telemetry = telemetry_collector or HardwareTelemetryCollector()
        self._state_callbacks: List[Callable[[ResourceDecision], None]] = []
        self._last_decision: Optional[ResourceDecision] = None

    @classmethod
    def from_yaml(cls, config_path: Union[str, Path]) -> ResourceGovernor:
        """Construct a ResourceGovernor from a YAML configuration file."""
        path = Path(config_path)
        if not path.exists():
            raise FileNotFoundError(f"Configuration file not found: {path}")

        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        idle_data = data.get("idle_detection", {})
        policy_data = data.get("resource_policy", {})
        priority_data = data.get("priority", {})

        # Merge priority fields into policy config
        combined_policy = {**policy_data, **priority_data}

        idle_config = IdleDetectorConfig(**idle_data)
        policy_config = ResourcePolicyConfig(**combined_policy)

        return cls(policy_config=policy_config, idle_config=idle_config)

    def register_state_callback(self, callback: Callable[[ResourceDecision], None]) -> None:
        """Register a callback to be triggered when a decision is evaluated."""
        self._state_callbacks.append(callback)

    def evaluate(self, current_job_running: bool = False) -> ResourceDecision:
        """Evaluate current system state and return a structured ResourceDecision.

        Args:
            current_job_running: If True, evaluates pause thresholds for an active job.
                                 If False, evaluates start/resume thresholds.

        Returns:
            ResourceDecision with state, eligibility, pause flag, and reasons.
        """
        # 1. Evaluate User Inactivity
        inactivity_sec = self.idle_detector.get_inactivity_seconds()
        activity_state = self.idle_detector.evaluate_state(inactivity_sec)

        # 2. Collect Hardware Telemetry
        snapshot = self.telemetry.collect(idle_seconds=inactivity_sec, activity_state=activity_state)

        reasons: List[str] = []

        # 3. User Primacy Gate
        if self.policy.user_primacy_enabled:
            if activity_state == UserActivityState.ACTIVE:
                reasons.append(BlockReason.USER_ACTIVE.value)
            elif activity_state == UserActivityState.IDLE_PENDING:
                reasons.append(BlockReason.IDLE_PENDING.value)

        # 4. Hardware Policy Evaluation with Hysteresis
        # A. AC Power Requirement
        # Optional AC still requires a reading to enforce a positive battery floor.
        floor = self.policy.battery_pause_percent if current_job_running else self.policy.battery_min_percent
        if not snapshot.power_status_known and (self.policy.require_ac or floor > 0):
            reasons.append(BlockReason.POWER_STATUS_UNKNOWN.value)
        elif self.policy.require_ac and not snapshot.ac_connected:
            reasons.append(BlockReason.AC_POWER_DISCONNECTED.value)

        # B. Battery Floor
        if snapshot.has_battery:
            if current_job_running:
                if snapshot.battery_percent < self.policy.battery_pause_percent:
                    reasons.append(BlockReason.BATTERY_BELOW_PAUSE.value)
            else:
                if snapshot.battery_percent < self.policy.battery_min_percent:
                    if snapshot.battery_percent >= self.policy.battery_pause_percent:
                        reasons.append(BlockReason.BATTERY_CHARGING_HYSTERESIS.value)
                    else:
                        reasons.append(BlockReason.BATTERY_BELOW_MINIMUM.value)

        # C. GPU Thermal Soft Ceiling & Hysteresis
        if snapshot.gpu_temp_celsius is not None:
            if current_job_running:
                if snapshot.gpu_temp_celsius > self.policy.gpu_temp_max_celsius:
                    reasons.append(BlockReason.GPU_TEMPERATURE_EXCEEDED.value)
            else:
                if snapshot.gpu_temp_celsius > self.policy.gpu_temp_resume_celsius:
                    if snapshot.gpu_temp_celsius <= self.policy.gpu_temp_max_celsius:
                        reasons.append(BlockReason.GPU_COOLING_DOWN_HYSTERESIS.value)
                    else:
                        reasons.append(BlockReason.GPU_TEMPERATURE_EXCEEDED.value)

        # D. System Free RAM & Hysteresis
        if current_job_running:
            if snapshot.free_ram_gb < self.policy.free_ram_pause_gb:
                reasons.append(BlockReason.INSUFFICIENT_FREE_RAM.value)
        else:
            if snapshot.free_ram_gb < self.policy.free_ram_min_gb:
                if snapshot.free_ram_gb >= self.policy.free_ram_pause_gb:
                    reasons.append(BlockReason.RAM_RECOVERY_HYSTERESIS.value)
                else:
                    reasons.append(BlockReason.INSUFFICIENT_FREE_RAM.value)

        # E. GPU Free VRAM & Hysteresis (if GPU is present)
        if snapshot.gpu_vram_free_gb is not None:
            if current_job_running:
                if snapshot.gpu_vram_free_gb < self.policy.gpu_vram_pause_free_gb:
                    reasons.append(BlockReason.INSUFFICIENT_GPU_VRAM.value)
            else:
                if snapshot.gpu_vram_free_gb < self.policy.gpu_vram_min_free_gb:
                    if snapshot.gpu_vram_free_gb >= self.policy.gpu_vram_pause_free_gb:
                        reasons.append(BlockReason.VRAM_RECOVERY_HYSTERESIS.value)
                    else:
                        reasons.append(BlockReason.INSUFFICIENT_GPU_VRAM.value)

        # F. CPU Utilization
        if current_job_running:
            if snapshot.cpu_percent > self.policy.cpu_max_percent:
                reasons.append(BlockReason.CPU_UTILIZATION_EXCEEDED.value)
        else:
            if snapshot.cpu_percent > self.policy.cpu_resume_percent:
                reasons.append(BlockReason.CPU_UTILIZATION_EXCEEDED.value)

        # 5. Determine State & Eligibility
        if activity_state == UserActivityState.ACTIVE:
            state = ResourceState.ACTIVE
            is_eligible = False
            should_pause = current_job_running
        elif activity_state == UserActivityState.IDLE_PENDING:
            state = ResourceState.IDLE_PENDING
            is_eligible = False
            should_pause = current_job_running
        elif len(reasons) > 0:
            state = ResourceState.BLOCKED
            is_eligible = False
            should_pause = current_job_running
        else:
            state = ResourceState.READY
            is_eligible = True
            should_pause = False

        metrics_dict = {
            "idle_seconds": round(snapshot.idle_seconds, 2),
            "user_activity_state": snapshot.user_activity_state.value,
            "power_status_known": snapshot.power_status_known,
            "ac_connected": snapshot.ac_connected,
            "has_battery": snapshot.has_battery,
            "battery_percent": round(snapshot.battery_percent, 1),
            "gpu_available": snapshot.gpu_available,
            "gpu_temp_celsius": round(snapshot.gpu_temp_celsius, 1) if snapshot.gpu_temp_celsius is not None else None,
            "gpu_vram_free_gb": round(snapshot.gpu_vram_free_gb, 2) if snapshot.gpu_vram_free_gb is not None else None,
            "free_ram_gb": round(snapshot.free_ram_gb, 2),
            "cpu_percent": round(snapshot.cpu_percent, 1),
            "current_job_running": current_job_running,
        }

        decision = ResourceDecision(
            state=state,
            is_eligible=is_eligible,
            should_pause=should_pause,
            reasons=reasons,
            metrics=metrics_dict,
        )

        self._last_decision = decision
        for cb in self._state_callbacks:
            try:
                cb(decision)
            except Exception as e:
                logger.error(f"Error in resource governor state callback: {e}")

        return decision

    def is_ready_to_start(self) -> bool:
        """Returns True if system is confirmed idle and all hardware policies permit starting."""
        decision = self.evaluate(current_job_running=False)
        return decision.is_eligible and decision.state == ResourceState.READY

    def should_pause_running_job(self) -> Tuple[bool, List[str]]:
        """Returns (True, [reasons]) if a running background job must be paused."""
        decision = self.evaluate(current_job_running=True)
        return decision.should_pause, decision.reasons
