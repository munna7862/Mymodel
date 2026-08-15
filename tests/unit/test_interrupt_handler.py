"""Unit Tests for TrainingInterruptHandler, Resource Reclamation & Latency Budget.

Sprint 15: Phase 9 (Autonomous Idle Training)
Story 15.2: User Interruption & Resource Reclamation
"""

import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from nova.scheduler.interrupt_handler import (
    InterruptionEvent,
    InterruptionReason,
    TrainingInterruptHandler,
)


@pytest.fixture
def handler() -> TrainingInterruptHandler:
    return TrainingInterruptHandler(latency_budget_ms=2500.0)


class TestTrainingInterruptHandler:
    """Test suite for TrainingInterruptHandler."""

    def test_default_state_is_not_interrupted(self, handler: TrainingInterruptHandler):
        """TC-INTR-01: Default state has no active interrupt and inference is ready."""
        assert not handler.is_interrupted
        assert handler.is_inference_ready
        assert handler.get_latest_interruption() is None
        assert handler.get_history() == []

    def test_request_interrupt_sets_state_and_event(self, handler: TrainingInterruptHandler):
        """TC-INTR-01: Requesting interrupt sets event and creates audit record."""
        event = handler.request_interrupt(
            reason=InterruptionReason.USER_ACTIVITY,
            details={"source": "keyboard_press"},
        )
        assert handler.is_interrupted
        assert not handler.is_inference_ready
        assert event.reason == "USER_ACTIVITY"
        assert event.details["source"] == "keyboard_press"
        assert event.requested_at_monotonic > 0
        assert handler.get_latest_interruption() == event

    def test_request_interrupt_is_idempotent(self, handler: TrainingInterruptHandler):
        """TC-INTR-06: Consecutive interrupt requests are idempotent and thread-safe."""
        event1 = handler.request_interrupt(InterruptionReason.USER_ACTIVITY)
        event2 = handler.request_interrupt(InterruptionReason.CHAT_REQUEST)

        assert event1 == event2
        assert len(handler.get_history()) == 1

    def test_callback_triggered_on_interrupt(self, handler: TrainingInterruptHandler):
        """TC-INTR-01: Registered callbacks are triggered when interrupt is requested."""
        cb_mock = MagicMock()
        handler.register_callback(cb_mock)

        event = handler.request_interrupt(InterruptionReason.THERMAL_THROTTLE)
        cb_mock.assert_called_once_with(event)

    def test_reclaim_resources_restores_inference_and_measures_latency(
        self,
        handler: TrainingInterruptHandler,
    ):
        """TC-INTR-03 & TC-INTR-04: Reclaiming resources restores inference and computes latency."""
        custom_hook = MagicMock()
        handler._cuda_reclaim_hook = custom_hook

        event = handler.request_interrupt(InterruptionReason.USER_ACTIVITY)
        assert not handler.is_inference_ready

        # Simulate small delay
        time.sleep(0.01)

        handler.reclaim_resources()
        custom_hook.assert_called_once()
        assert handler.is_inference_ready
        assert event.resources_reclaimed
        assert event.total_latency_ms is not None
        assert event.total_latency_ms >= 10.0
        assert event.within_budget is True

    def test_notify_step_boundary_acknowledges_and_reclaims(
        self,
        handler: TrainingInterruptHandler,
        tmp_path: Path,
    ):
        """TC-INTR-02: Step boundary notification records step, checkpoint and reclaims."""
        handler.request_interrupt(InterruptionReason.BATTERY_LOW)
        ckpt_dir = tmp_path / "checkpoint-15"

        handler.notify_step_boundary(step=15, checkpoint_path=ckpt_dir)

        event = handler.get_latest_interruption()
        assert event is not None
        assert event.step_at_interrupt == 15
        assert event.checkpoint_path == str(ckpt_dir)
        assert event.acknowledged_at_monotonic is not None
        assert handler.is_inference_ready

    def test_reset_clears_interrupt_state(self, handler: TrainingInterruptHandler):
        """Handler reset clears active interrupt and restores ready state for new runs."""
        handler.request_interrupt(InterruptionReason.USER_ACTIVITY)
        assert handler.is_interrupted

        handler.reset()
        assert not handler.is_interrupted
        assert handler.is_inference_ready
        assert handler._active_interruption is None
        # History is retained
        assert len(handler.get_history()) == 1

    def test_latency_budget_exceeded_flag(self):
        """TC-INTR-05: Exceeded latency budget correctly records within_budget = False."""
        strict_handler = TrainingInterruptHandler(latency_budget_ms=1.0)
        event = strict_handler.request_interrupt(InterruptionReason.USER_ACTIVITY)

        time.sleep(0.01)  # 10ms > 1ms budget
        strict_handler.reclaim_resources()

        assert event.within_budget is False
