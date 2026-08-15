"""User Interruption Handler, Resource Reclamation & Latency Budget Tracker.

Sprint 15: Phase 9 (Autonomous Idle Training)
Story 15.2: User Interruption & Resource Reclamation

Provides thread-safe cooperative cancellation tokens, safe step-boundary interception,
immediate hardware resource reclamation (CUDA VRAM cache flush, memory GC),
and deterministic latency budget measurement for restoring interactive inference capacity.
"""

from __future__ import annotations

import datetime
import gc
import logging
import threading
import time
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class InterruptionReason(str, Enum):
    """Categorical reasons for interrupting or pausing background training."""

    USER_ACTIVITY = "USER_ACTIVITY"
    CHAT_REQUEST = "CHAT_REQUEST"
    THERMAL_THROTTLE = "THERMAL_THROTTLE"
    BATTERY_LOW = "BATTERY_LOW"
    AC_DISCONNECTED = "AC_DISCONNECTED"
    RAM_INSUFFICIENT = "RAM_INSUFFICIENT"
    MANUAL_STOP = "MANUAL_STOP"
    SHUTDOWN = "SHUTDOWN"


class InterruptionEvent(BaseModel):
    """Audit record capturing an interruption occurrence, reason, and latency metrics."""

    reason: str
    requested_at_monotonic: float
    requested_at_utc: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    acknowledged_at_monotonic: Optional[float] = None
    step_at_interrupt: Optional[int] = None
    checkpoint_path: Optional[str] = None
    resources_reclaimed: bool = False
    reclaimed_at_monotonic: Optional[float] = None
    inference_restored_at_monotonic: Optional[float] = None
    total_latency_ms: Optional[float] = None
    within_budget: Optional[bool] = None
    details: Dict[str, Any] = Field(default_factory=dict)


class TrainingInterruptHandler:
    """Thread-safe cooperative interruption and resource reclamation manager.
    
    Ensures background training halts cleanly at safe step boundaries, releases
    GPU VRAM and system memory, and restores user inference capacity within SLA.
    """

    def __init__(
        self,
        latency_budget_ms: float = 2500.0,
        cuda_reclaim_hook: Optional[Callable[[], None]] = None,
    ) -> None:
        """Initialize the interrupt handler.

        Args:
            latency_budget_ms: Maximum allowable latency (in ms) from interrupt request
                               to full inference capacity restoration. Default 2500ms.
            cuda_reclaim_hook: Optional custom callback for hardware resource cleanup.
        """
        self.latency_budget_ms = latency_budget_ms
        self._cuda_reclaim_hook = cuda_reclaim_hook

        self._lock = threading.Lock()
        self._interrupt_event = threading.Event()
        self._inference_ready_event = threading.Event()
        self._inference_ready_event.set()  # Ready by default when no training is active

        self._active_interruption: Optional[InterruptionEvent] = None
        self._interruption_history: List[InterruptionEvent] = []
        self._on_interrupt_callbacks: List[Callable[[InterruptionEvent], None]] = []

    @property
    def is_interrupted(self) -> bool:
        """Return True if an interruption has been requested and not yet reset."""
        return self._interrupt_event.is_set()

    @property
    def is_inference_ready(self) -> bool:
        """Return True if resources are freed and interactive inference capacity is restored."""
        return self._inference_ready_event.is_set()

    def register_callback(self, callback: Callable[[InterruptionEvent], None]) -> None:
        """Register a notification callback executed when an interruption occurs."""
        with self._lock:
            self._on_interrupt_callbacks.append(callback)

    def request_interrupt(
        self,
        reason: Union[InterruptionReason, str] = InterruptionReason.USER_ACTIVITY,
        details: Optional[Dict[str, Any]] = None,
    ) -> InterruptionEvent:
        """Signal cooperative cancellation to any running background training job.

        Args:
            reason: The categorical reason for interruption.
            details: Optional metadata context.

        Returns:
            The created InterruptionEvent.
        """
        reason_str = reason.value if isinstance(reason, InterruptionReason) else str(reason)
        now_mono = time.perf_counter()

        with self._lock:
            if self._interrupt_event.is_set() and self._active_interruption is not None:
                logger.info(f"Interruption already requested ({self._active_interruption.reason}). Idempotent acknowledgment.")
                return self._active_interruption

            self._inference_ready_event.clear()
            self._interrupt_event.set()

            event = InterruptionEvent(
                reason=reason_str,
                requested_at_monotonic=now_mono,
                details=details or {},
            )
            self._active_interruption = event
            self._interruption_history.append(event)
            logger.warning(f"Training interruption requested: reason='{reason_str}' at monotonic {now_mono:.4f}")

        # Trigger callbacks outside lock
        for cb in self._on_interrupt_callbacks:
            try:
                cb(event)
            except Exception as e:
                logger.error(f"Error in interrupt callback: {e}")

        return event

    def notify_step_boundary(
        self,
        step: int,
        checkpoint_path: Optional[Union[str, Path]] = None,
    ) -> None:
        """Acknowledge interrupt at a safe step checkpoint boundary and execute cleanup.

        Args:
            step: The training step number where execution stopped.
            checkpoint_path: Path to the safe checkpoint saved on boundary.
        """
        with self._lock:
            if not self._interrupt_event.is_set() or self._active_interruption is None:
                return

            event = self._active_interruption
            event.acknowledged_at_monotonic = time.perf_counter()
            event.step_at_interrupt = step
            if checkpoint_path:
                event.checkpoint_path = str(checkpoint_path)

        # Reclaim resources
        self.reclaim_resources()

    def reclaim_resources(self) -> None:
        """Purge GPU VRAM cache, collect garbage, and restore inference capacity."""
        with self._lock:
            # 1. Custom or PyTorch CUDA VRAM cleanup
            if self._cuda_reclaim_hook:
                try:
                    self._cuda_reclaim_hook()
                except Exception as e:
                    logger.error(f"Error in custom CUDA reclaim hook: {e}")
            else:
                try:
                    import torch  # type: ignore
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                        torch.cuda.ipc_collect()
                except ImportError:
                    pass
                except Exception as e:
                    logger.debug(f"Torch CUDA empty_cache notice: {e}")

            # 2. System garbage collection
            gc.collect()

            # 3. Mark completion & measure latency
            now_mono = time.perf_counter()
            if self._active_interruption is not None:
                event = self._active_interruption
                event.resources_reclaimed = True
                event.reclaimed_at_monotonic = now_mono
                event.inference_restored_at_monotonic = now_mono

                latency_ms = (now_mono - event.requested_at_monotonic) * 1000.0
                event.total_latency_ms = round(latency_ms, 2)
                event.within_budget = latency_ms <= self.latency_budget_ms

                logger.info(
                    f"Training resources reclaimed and inference capacity restored in {latency_ms:.2f} ms "
                    f"(budget: {self.latency_budget_ms:.2f} ms, within_budget: {event.within_budget})"
                )

            self._inference_ready_event.set()

    def reset(self) -> None:
        """Reset interruption state so new background training cycles can begin."""
        with self._lock:
            self._interrupt_event.clear()
            self._active_interruption = None
            self._inference_ready_event.set()
            logger.info("Training interrupt handler reset to ready state.")

    def get_latest_interruption(self) -> Optional[InterruptionEvent]:
        """Return the most recent interruption event."""
        with self._lock:
            return self._active_interruption or (self._interruption_history[-1] if self._interruption_history else None)

    def get_history(self) -> List[InterruptionEvent]:
        """Return full audit log of interruption events."""
        with self._lock:
            return list(self._interruption_history)
