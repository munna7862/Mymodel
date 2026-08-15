"""Nova User Inactivity Detector & State Machine.

Sprint 14: Phase 9 (Autonomous Idle Training)
Story 14.1: User Inactivity Detector

Monitors user mouse and keyboard activity on Windows using ctypes
GetLastInputInfo, exposing a deterministic, testable state machine.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import platform
import sys
import time
from enum import Enum
from typing import Callable, Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class UserActivityState(str, Enum):
    """Deterministic states for user keyboard/mouse activity."""

    ACTIVE = "ACTIVE"
    IDLE_PENDING = "IDLE_PENDING"
    IDLE_CONFIRMED = "IDLE_CONFIRMED"


class IdleDetectorConfig(BaseModel):
    """Configuration schema for user inactivity detection."""

    idle_threshold_seconds: float = Field(
        default=1200.0,
        ge=1.0,
        description="Duration of inactivity required to confirm idle state (default: 20m / 1200s).",
    )
    pending_threshold_seconds: float = Field(
        default=60.0,
        ge=0.0,
        description="Duration of inactivity before entering IDLE_PENDING state (default: 60s).",
    )
    poll_interval_seconds: float = Field(
        default=5.0,
        ge=0.1,
        description="Interval between background idle polls (default: 5.0s).",
    )


class LASTINPUTINFO(ctypes.Structure):
    """Windows API struct for GetLastInputInfo."""

    _fields_ = [
        ("cbSize", ctypes.wintypes.UINT),
        ("dwTime", ctypes.wintypes.DWORD),
    ]


class WindowsInputProbe:
    """Native Windows User32 input probe using GetLastInputInfo."""

    def __init__(self) -> None:
        self._is_windows = platform.system() == "Windows"
        self._user32 = None
        self._kernel32 = None
        if self._is_windows:
            try:
                self._user32 = ctypes.windll.user32
                self._kernel32 = ctypes.windll.kernel32
            except Exception as e:
                logger.warning(f"Failed to load Windows User32/Kernel32 libraries: {e}")

    def __call__(self) -> float:
        """Returns elapsed inactivity duration in seconds."""
        if not self._is_windows or self._user32 is None or self._kernel32 is None:
            # Non-Windows or library load failure fallback
            return 0.0

        try:
            lii = LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(LASTINPUTINFO)

            if not self._user32.GetLastInputInfo(ctypes.byref(lii)):
                logger.warning("GetLastInputInfo returned 0 (failed). Returning 0.0s inactivity.")
                return 0.0

            # Prefer GetTickCount64 if available to avoid 49.7-day rollover
            if hasattr(self._kernel32, "GetTickCount64"):
                current_tick = self._kernel32.GetTickCount64()
            else:
                current_tick = self._kernel32.GetTickCount()

            # dwTime is 32-bit DWORD
            last_input_tick = lii.dwTime
            
            # Handle possible 32-bit tick wrapping if GetTickCount was used
            elapsed_ms = (current_tick & 0xFFFFFFFF) - last_input_tick
            if elapsed_ms < 0:
                elapsed_ms += 0x100000000

            elapsed_seconds = max(0.0, float(elapsed_ms) / 1000.0)
            return elapsed_seconds
        except Exception as e:
            logger.error(f"Error querying Windows input telemetry: {e}")
            return 0.0


class IdleDetector:
    """Deterministic User Inactivity Detector and State Machine.

    Exposes an observable state machine transitioning between:
      ACTIVE -> IDLE_PENDING -> IDLE_CONFIRMED -> ACTIVE (on user input)
    """

    def __init__(
        self,
        config: Optional[IdleDetectorConfig] = None,
        probe: Optional[Callable[[], float]] = None,
    ) -> None:
        self.config = config or IdleDetectorConfig()
        if self.config.pending_threshold_seconds > self.config.idle_threshold_seconds:
            logger.warning(
                "pending_threshold_seconds exceeds idle_threshold_seconds; "
                "clamping pending_threshold to idle_threshold."
            )
            self.config.pending_threshold_seconds = self.config.idle_threshold_seconds

        self._probe = probe or WindowsInputProbe()
        self._last_state: UserActivityState = UserActivityState.ACTIVE
        self._last_inactivity_seconds: float = 0.0

    def get_inactivity_seconds(self) -> float:
        """Poll the input probe and return current user inactivity in seconds."""
        try:
            inactivity = float(self._probe())
            self._last_inactivity_seconds = max(0.0, inactivity)
        except Exception as e:
            logger.error(f"Failed to poll input probe: {e}")
            self._last_inactivity_seconds = 0.0
        return self._last_inactivity_seconds

    def evaluate_state(self, inactivity_seconds: Optional[float] = None) -> UserActivityState:
        """Evaluate and return the deterministic UserActivityState for given or current inactivity."""
        if inactivity_seconds is None:
            inactivity_seconds = self.get_inactivity_seconds()
        else:
            self._last_inactivity_seconds = max(0.0, float(inactivity_seconds))

        if self._last_inactivity_seconds >= self.config.idle_threshold_seconds:
            new_state = UserActivityState.IDLE_CONFIRMED
        elif self._last_inactivity_seconds >= self.config.pending_threshold_seconds:
            new_state = UserActivityState.IDLE_PENDING
        else:
            new_state = UserActivityState.ACTIVE

        if new_state != self._last_state:
            logger.info(
                f"UserActivityState transition: {self._last_state.value} -> {new_state.value} "
                f"(Inactivity: {self._last_inactivity_seconds:.1f}s, Threshold: {self.config.idle_threshold_seconds:.1f}s)"
            )
            self._last_state = new_state

        return new_state

    @property
    def current_state(self) -> UserActivityState:
        """Return the current evaluated activity state."""
        return self.evaluate_state()

    def is_idle(self) -> bool:
        """Returns True only if user activity state is confirmed IDLE."""
        return self.evaluate_state() == UserActivityState.IDLE_CONFIRMED

    def is_pending(self) -> bool:
        """Returns True if user inactivity is in IDLE_PENDING."""
        return self.evaluate_state() == UserActivityState.IDLE_PENDING

    def is_active(self) -> bool:
        """Returns True if user is actively interacting."""
        return self.evaluate_state() == UserActivityState.ACTIVE

    def reset(self) -> None:
        """Reset state machine to ACTIVE."""
        self._last_state = UserActivityState.ACTIVE
        self._last_inactivity_seconds = 0.0
