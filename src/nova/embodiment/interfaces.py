"""Embodiment Provider Interfaces for Nova.

Defines decoupled multimodal and sensory-motor provider interfaces (Vision, Audio, Sensor, Actuator).
Guarantees strictly zero physical actuation side effects in this phase.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("nova.embodiment")


class PhysicalActuationDisabledError(RuntimeError):
    """Raised when an action attempts real-world physical actuation in a simulation-only phase."""

    pass


@dataclass
class VisionFrame:
    """Represents a visual capture frame from a camera or synthetic stream."""

    frame_id: str
    width: int
    height: int
    channels: int = 3
    data_format: str = "rgb24"
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass
class AudioBuffer:
    """Represents an audio chunk from microphone or synthesis source."""

    buffer_id: str
    sample_rate_hz: int = 16000
    channels: int = 1
    duration_ms: float = 0.0
    format: str = "pcm_s16le"
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass
class SensorTelemetry:
    """Structured telemetry readings from spatial, thermal, or environmental sensors."""

    sensor_id: str
    sensor_type: str  # e.g., 'imu', 'thermal', 'proximity', 'battery'
    readings: Dict[str, float]
    units: Dict[str, str] = field(default_factory=dict)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass
class ActuatorCommand:
    """Command targeted to a physical or virtual robotic actuator."""

    actuator_id: str
    action_name: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    is_dry_run: bool = True


@dataclass
class ActuatorResult:
    """Execution status for an actuator command."""

    command_id: str
    actuator_id: str
    success: bool
    is_simulated: bool = True
    message: str = "Simulated action executed (zero physical side effects)."
    telemetry_feedback: Dict[str, Any] = field(default_factory=dict)


class VisionProvider(ABC):
    """Abstract interface for visual sensors and camera capture pipelines."""

    @abstractmethod
    def capture_frame(self) -> VisionFrame:
        """Capture a visual frame."""
        pass

    @abstractmethod
    def get_resolution(self) -> Tuple[int, int]:
        """Return (width, height) resolution of the vision sensor."""
        pass


class AudioProvider(ABC):
    """Abstract interface for audio capture and acoustic synthesis."""

    @abstractmethod
    def capture_audio(self, duration_ms: float = 1000.0) -> AudioBuffer:
        """Capture an audio snippet."""
        pass

    @abstractmethod
    def synthesize_speech(self, text: str) -> AudioBuffer:
        """Synthesize text into an audio buffer."""
        pass


class SensorProvider(ABC):
    """Abstract interface for environmental and internal robot telemetry."""

    @abstractmethod
    def read_telemetry(self) -> List[SensorTelemetry]:
        """Read instantaneous sensor telemetry values."""
        pass

    @abstractmethod
    def list_sensors(self) -> List[str]:
        """List available sensor IDs."""
        pass


class ActuatorProvider(ABC):
    """Abstract interface for robotic actuation and motor control."""

    @abstractmethod
    def execute_action(self, command: ActuatorCommand) -> ActuatorResult:
        """Execute motor or robotic action."""
        pass

    @abstractmethod
    def get_safety_status(self) -> Dict[str, Any]:
        """Return safety limits and physical actuation lock status."""
        pass


# ---------------------------------------------------------------------------
# Simulated / Mock Implementations (Strictly Zero Physical Side Effects)
# ---------------------------------------------------------------------------


class MockVisionProvider(VisionProvider):
    """Synthetic vision provider returning virtual frame metadata."""

    def __init__(self, width: int = 1920, height: int = 1080):
        self.width = width
        self.height = height
        self._counter = 0

    def capture_frame(self) -> VisionFrame:
        self._counter += 1
        return VisionFrame(
            frame_id=f"frame-{self._counter:06d}",
            width=self.width,
            height=self.height,
            channels=3,
            data_format="rgb24",
            metadata={"source": "mock_vision_sensor", "exposure_ms": 16.6},
        )

    def get_resolution(self) -> Tuple[int, int]:
        return (self.width, self.height)


class MockAudioProvider(AudioProvider):
    """Synthetic audio provider returning virtual audio buffers."""

    def __init__(self, sample_rate_hz: int = 16000):
        self.sample_rate_hz = sample_rate_hz
        self._counter = 0

    def capture_audio(self, duration_ms: float = 1000.0) -> AudioBuffer:
        self._counter += 1
        return AudioBuffer(
            buffer_id=f"audio-in-{self._counter:06d}",
            sample_rate_hz=self.sample_rate_hz,
            channels=1,
            duration_ms=duration_ms,
            metadata={"source": "mock_microphone"},
        )

    def synthesize_speech(self, text: str) -> AudioBuffer:
        self._counter += 1
        return AudioBuffer(
            buffer_id=f"audio-out-{self._counter:06d}",
            sample_rate_hz=self.sample_rate_hz,
            channels=1,
            duration_ms=float(len(text) * 50),
            metadata={"source": "mock_tts", "text": text},
        )


class MockSensorProvider(SensorProvider):
    """Synthetic sensor provider returning simulated IMU and thermal metrics."""

    def __init__(self):
        self.sensors = ["imu_main", "battery_main", "thermal_soc"]

    def read_telemetry(self) -> List[SensorTelemetry]:
        return [
            SensorTelemetry(
                sensor_id="imu_main",
                sensor_type="imu",
                readings={"pitch": 0.0, "roll": 0.0, "yaw": 0.0, "accel_z": 9.81},
                units={"pitch": "deg", "roll": "deg", "yaw": "deg", "accel_z": "m/s^2"},
            ),
            SensorTelemetry(
                sensor_id="battery_main",
                sensor_type="battery",
                readings={"voltage": 24.2, "percentage": 98.5, "current_draw": 1.2},
                units={"voltage": "V", "percentage": "%", "current_draw": "A"},
            ),
            SensorTelemetry(
                sensor_id="thermal_soc",
                sensor_type="thermal",
                readings={"temp_c": 42.5},
                units={"temp_c": "degC"},
            ),
        ]

    def list_sensors(self) -> List[str]:
        return list(self.sensors)


class SafeSimulatedActuatorProvider(ActuatorProvider):
    """Actuator provider that strictly permits simulated / dry-run actions and rejects physical actuation."""

    def __init__(self, allow_physical_actuation: bool = False):
        self.allow_physical_actuation = allow_physical_actuation
        self._command_log: List[ActuatorCommand] = []

    def execute_action(self, command: ActuatorCommand) -> ActuatorResult:
        if not command.is_dry_run and not self.allow_physical_actuation:
            raise PhysicalActuationDisabledError(
                f"Physical actuation for '{command.action_name}' is disabled in this phase. "
                "Only simulated (is_dry_run=True) execution is permitted."
            )

        self._command_log.append(command)
        logger.info(
            "Simulated actuator command '%s' on '%s' recorded with zero physical side-effects.",
            command.action_name,
            command.actuator_id,
        )

        return ActuatorResult(
            command_id=f"cmd-{len(self._command_log):05d}",
            actuator_id=command.actuator_id,
            success=True,
            is_simulated=True,
            message=f"Simulated {command.action_name} processed safely without physical side-effects.",
            telemetry_feedback={"status": "simulated_ok"},
        )

    def get_safety_status(self) -> Dict[str, Any]:
        return {
            "physical_actuation_enabled": self.allow_physical_actuation,
            "safety_interlock": "ACTIVE_SIMULATION_ONLY",
            "commands_executed_count": len(self._command_log),
        }


class EmbodimentManager:
    """Orchestrates all embodiment providers under strict safety constraints."""

    def __init__(
        self,
        vision_provider: Optional[VisionProvider] = None,
        audio_provider: Optional[AudioProvider] = None,
        sensor_provider: Optional[SensorProvider] = None,
        actuator_provider: Optional[ActuatorProvider] = None,
    ):
        self.vision = vision_provider or MockVisionProvider()
        self.audio = audio_provider or MockAudioProvider()
        self.sensor = sensor_provider or MockSensorProvider()
        self.actuator = actuator_provider or SafeSimulatedActuatorProvider()

    def get_system_health(self) -> Dict[str, Any]:
        """Return operational state across all connected embodiment interfaces."""
        return {
            "vision_resolution": self.vision.get_resolution(),
            "sensors_available": self.sensor.list_sensors(),
            "actuator_safety": self.actuator.get_safety_status(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
