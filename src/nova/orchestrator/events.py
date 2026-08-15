"""Asynchronous Event Bus and Telemetry Events for Project NOVA Orchestrator."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Coroutine, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


class EventType(str, Enum):
    """Types of telemetry events emitted by the orchestrator and subsystems."""

    SYSTEM_STATUS = "system_status"
    THOUGHT_STEP = "thought_step"
    AGENT_ROLE_TURN = "agent_role_turn"
    TOOL_EXECUTION = "tool_execution"
    MEMORY_CONSOLIDATION = "memory_consolidation"
    TRAINING_EVENT = "training_event"
    MISSION_PROGRESS = "mission_progress"
    ERROR_LOGGED = "error_logged"


@dataclass
class TelemetryEvent:
    """Structured telemetry event payload."""

    event_type: EventType
    source_component: str
    payload: Dict[str, Any]
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    level: str = "INFO"

    def to_dict(self) -> Dict[str, Any]:
        """Convert event to serializable dictionary."""
        return {
            "event_id": self.event_id,
            "event_type": self.event_type.value
            if isinstance(self.event_type, EventType)
            else str(self.event_type),
            "source_component": self.source_component,
            "timestamp": self.timestamp,
            "level": self.level,
            "payload": self.payload,
        }


# Type alias for event listeners
EventListener = Callable[[TelemetryEvent], Coroutine[Any, Any, None]]


class EventBus:
    """Asynchronous pub/sub event bus with subscription filtering and error isolation."""

    def __init__(self, max_history: int = 500) -> None:
        self._listeners: Dict[Optional[EventType], List[EventListener]] = {}
        self._history: List[TelemetryEvent] = []
        self._max_history = max_history
        self._lock = asyncio.Lock()

    def subscribe(
        self,
        listener: EventListener,
        event_type: Optional[EventType] = None,
    ) -> None:
        """Subscribe a listener to specific event type or all events if None."""
        if event_type not in self._listeners:
            self._listeners[event_type] = []
        if listener not in self._listeners[event_type]:
            self._listeners[event_type].append(listener)

    def unsubscribe(
        self,
        listener: EventListener,
        event_type: Optional[EventType] = None,
    ) -> None:
        """Unsubscribe a listener."""
        if event_type in self._listeners and listener in self._listeners[event_type]:
            self._listeners[event_type].remove(listener)

    async def publish(self, event: TelemetryEvent) -> None:
        """Publish an event to all matching subscribers with error isolation."""
        async with self._lock:
            self._history.append(event)
            if len(self._history) > self._max_history:
                self._history.pop(0)

        # Gather target listeners: specific + global
        target_listeners: List[EventListener] = []
        if event.event_type in self._listeners:
            target_listeners.extend(self._listeners[event.event_type])
        if None in self._listeners:
            target_listeners.extend(self._listeners[None])

        # Execute all listeners safely
        for listener in target_listeners:
            try:
                res = listener(event)
                if asyncio.iscoroutine(res):
                    await res
            except Exception as e:
                logger.error(
                    "Error executing event listener %s for event %s: %s",
                    getattr(listener, "__name__", str(listener)),
                    event.event_id,
                    e,
                    exc_info=True,
                )

    def get_recent_events(
        self,
        limit: int = 50,
        event_type: Optional[EventType] = None,
    ) -> List[TelemetryEvent]:
        """Retrieve recent events from the in-memory history buffer."""
        filtered = [
            e
            for e in self._history
            if event_type is None or e.event_type == event_type
        ]
        return filtered[-limit:]

    def clear(self) -> None:
        """Clear all listeners and history buffer."""
        self._listeners.clear()
        self._history.clear()
