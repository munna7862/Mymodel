"""Unit tests for EventBus, TelemetryEvent, and NovaOrchestrator."""

import asyncio
import pytest
from typing import Any, Dict, List

from nova.identity.manager import IdentityManager
from nova.model.mock import MockProvider
from nova.orchestrator.events import EventBus, EventType, TelemetryEvent
from nova.orchestrator.runner import NovaOrchestrator
from nova.tools.policy import ToolPolicyEngine
from nova.tools.registry import ToolRegistry


@pytest.mark.asyncio
async def test_event_bus_publish_and_subscribe() -> None:
    bus = EventBus()
    received: List[TelemetryEvent] = []

    async def listener(event: TelemetryEvent) -> None:
        received.append(event)

    bus.subscribe(listener, event_type=EventType.THOUGHT_STEP)

    event1 = TelemetryEvent(
        event_type=EventType.THOUGHT_STEP,
        source_component="test",
        payload={"step": 1},
    )
    event2 = TelemetryEvent(
        event_type=EventType.SYSTEM_STATUS,
        source_component="test",
        payload={"status": "ok"},
    )

    await bus.publish(event1)
    await bus.publish(event2)

    assert len(received) == 1
    assert received[0].payload == {"step": 1}
    assert received[0].event_type == EventType.THOUGHT_STEP


@pytest.mark.asyncio
async def test_event_bus_global_listener() -> None:
    bus = EventBus()
    received: List[TelemetryEvent] = []

    async def global_listener(event: TelemetryEvent) -> None:
        received.append(event)

    bus.subscribe(global_listener, event_type=None)

    await bus.publish(
        TelemetryEvent(
            event_type=EventType.TOOL_EXECUTION,
            source_component="tools",
            payload={"tool": "search"},
        )
    )
    await bus.publish(
        TelemetryEvent(
            event_type=EventType.TRAINING_EVENT,
            source_component="qlora",
            payload={"loss": 0.25},
        )
    )

    assert len(received) == 2


@pytest.mark.asyncio
async def test_event_bus_listener_exception_isolation() -> None:
    bus = EventBus()
    good_received: List[TelemetryEvent] = []

    async def faulty_listener(event: TelemetryEvent) -> None:
        raise RuntimeError("Simulated listener crash")

    async def good_listener(event: TelemetryEvent) -> None:
        good_received.append(event)

    bus.subscribe(faulty_listener)
    bus.subscribe(good_listener)

    event = TelemetryEvent(
        event_type=EventType.SYSTEM_STATUS,
        source_component="test",
        payload={"msg": "safe"},
    )
    # Should not raise exception
    await bus.publish(event)

    assert len(good_received) == 1


@pytest.mark.asyncio
async def test_nova_orchestrator_lifecycle_and_status() -> None:
    provider = MockProvider(model_name="MockProvider", default_response="Orchestrator ready response")
    bus = EventBus()
    orchestrator = NovaOrchestrator(
        provider=provider,
        event_bus=bus,
    )

    status_before = orchestrator.get_status()
    assert not status_before["initialized"]
    assert not status_before["running"]

    await orchestrator.initialize()
    status_after = orchestrator.get_status()
    assert status_after["initialized"]
    assert status_after["running"]
    assert status_after["model_name"] == "MockProvider"

    await orchestrator.shutdown()
    status_shutdown = orchestrator.get_status()
    assert not status_shutdown["running"]


@pytest.mark.asyncio
async def test_nova_orchestrator_process_query() -> None:
    provider = MockProvider(default_response="Simulated answer about biology")
    bus = EventBus()
    orchestrator = NovaOrchestrator(
        provider=provider,
        event_bus=bus,
    )

    result = await orchestrator.process_query(
        prompt="Explain photosynthesis",
        user_id="user_123",
    )

    assert "response" in result
    assert result["response"] == "Simulated answer about biology"
    assert result["duration_seconds"] >= 0.0

    recent_events = bus.get_recent_events()
    assert any(e.event_type == EventType.THOUGHT_STEP for e in recent_events)
    await orchestrator.shutdown()


@pytest.mark.asyncio
async def test_nova_orchestrator_autonomous_cycle() -> None:
    provider = MockProvider(default_response="Autonomous cycle findings")
    orchestrator = NovaOrchestrator(provider=provider)

    cycle_res = await orchestrator.run_autonomous_cycle(topic="quantum_computing")
    assert "status" in cycle_res
    assert "duration_ms" in cycle_res
    await orchestrator.shutdown()
