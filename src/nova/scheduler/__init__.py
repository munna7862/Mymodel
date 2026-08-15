"""Nova Scheduler, Resource Governor, and Autonomous Training Package.

Sprint 14: Hardware Telemetry, Idle Detector & Resource Governor
Sprint 15: Closed-Loop Idle Autonomous Training & User Interruption
"""

from nova.scheduler.idle_detector import (
    IdleDetector,
    IdleDetectorConfig,
    UserActivityState,
    WindowsInputProbe,
)
from nova.scheduler.interrupt_handler import (
    InterruptionEvent,
    InterruptionReason,
    TrainingInterruptHandler,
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
from nova.scheduler.training_scheduler import (
    TrainingCycleResult,
    TrainingScheduler,
    TrainingSchedulerConfig,
    TrainingSchedulerState,
)

__all__ = [
    # Idle Detector
    "UserActivityState",
    "IdleDetectorConfig",
    "WindowsInputProbe",
    "IdleDetector",
    # Resource Governor
    "ResourceState",
    "BlockReason",
    "ResourcePolicyConfig",
    "HardwareSnapshot",
    "ResourceDecision",
    "HardwareTelemetryCollector",
    "ResourceGovernor",
    # Interruption & Resource Reclamation
    "InterruptionReason",
    "InterruptionEvent",
    "TrainingInterruptHandler",
    # Training Scheduler
    "TrainingSchedulerState",
    "TrainingSchedulerConfig",
    "TrainingCycleResult",
    "TrainingScheduler",
]
