"""Unified Runtime Orchestrator for Project NOVA."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional

from nova.agents.coordinator import SequentialCognitiveCoordinator
from nova.identity.manager import IdentityManager
from nova.memory.models import MemoryItemCreate, MemoryType
from nova.memory.retrieval import HybridRetrievalEngine
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.model.mock import MockProvider
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest
from nova.orchestrator.events import EventBus, EventType, TelemetryEvent
from nova.tools.policy import ToolCapability, ToolPolicyEngine
from nova.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class NovaOrchestrator:
    """Central runtime coordinator unifying memory, cognitive agents, tools, and telemetry."""

    def __init__(
        self,
        provider: Optional[ModelProvider] = None,
        identity_manager: Optional[IdentityManager] = None,
        memory_store: Optional[SQLiteMemoryStore] = None,
        retrieval_engine: Optional[HybridRetrievalEngine] = None,
        tool_registry: Optional[ToolRegistry] = None,
        tool_policy: Optional[ToolPolicyEngine] = None,
        event_bus: Optional[EventBus] = None,
    ) -> None:
        self.provider = provider or MockProvider()
        self.identity_manager = identity_manager or IdentityManager()
        self.memory_store = memory_store
        self.retrieval_engine = retrieval_engine
        self.tool_registry = tool_registry or ToolRegistry()
        self.tool_policy = tool_policy or ToolPolicyEngine()
        self.event_bus = event_bus or EventBus()
        self.cognitive_coordinator = SequentialCognitiveCoordinator(model_provider=self.provider)

        self._initialized = False
        self._running = False
        self._start_time = time.time()

    async def initialize(self) -> None:
        """Initialize all subsystems and emit system status event."""
        if self._initialized:
            return

        if self.memory_store is not None:
            await self.memory_store.initialize()

        self._initialized = True
        self._running = True

        await self.event_bus.publish(
            TelemetryEvent(
                event_type=EventType.SYSTEM_STATUS,
                source_component="orchestrator",
                payload={
                    "status": "ready",
                    "model_provider": getattr(
                        self.provider, "model_name", "MockProvider"
                    ),
                    "memory_initialized": self.memory_store is not None,
                    "tools_count": len(self.tool_registry.list_tools()),
                },
            )
        )
        logger.info("NovaOrchestrator initialized successfully.")

    async def shutdown(self) -> None:
        """Gracefully shut down runtime and release all resources."""
        if not self._running:
            return

        self._running = False
        await self.event_bus.publish(
            TelemetryEvent(
                event_type=EventType.SYSTEM_STATUS,
                source_component="orchestrator",
                payload={"status": "shutting_down"},
            )
        )

        if self.memory_store is not None:
            try:
                await self.memory_store.close()
            except Exception as e:
                logger.warning("Error closing memory store: %s", e)

        logger.info("NovaOrchestrator shut down cleanly.")

    async def process_query(
        self,
        prompt: str,
        user_id: str = "default",
        with_tools: bool = True,
    ) -> Dict[str, Any]:
        """Process an interactive user query through the cognitive stack."""
        if not self._initialized:
            await self.initialize()

        start_t = time.time()

        # 1. Retrieve relevant memory context
        memory_context: List[str] = []
        if self.retrieval_engine is not None:
            try:
                results = await self.retrieval_engine.retrieve(prompt, limit=3)
                memory_context = [r.memory_item.content for r in results]
            except Exception as e:
                logger.warning("Retrieval error in orchestrator: %s", e)

        # 2. Emit start event
        await self.event_bus.publish(
            TelemetryEvent(
                event_type=EventType.THOUGHT_STEP,
                source_component="orchestrator",
                payload={"stage": "query_start", "prompt": prompt, "user_id": user_id},
            )
        )

        # 3. Model Generation
        system_prompt = self.identity_manager.render_system_prompt()
        if memory_context:
            system_prompt += "\n\nRelevant Context:\n" + "\n".join(f"- {c}" for c in memory_context)

        gen_result = await self.provider.generate(
            GenerationRequest(
                prompt=prompt,
                system_prompt=system_prompt,
            )
        )
        response_text = gen_result.text

        # 4. Tool execution check (mock or real if tool requested)
        tool_results: List[Dict[str, Any]] = []
        if with_tools and "tool:" in response_text.lower():
            pass

        duration = time.time() - start_t

        # 5. Store conversation in memory if engine present
        if self.memory_store is not None:
            try:
                await self.memory_store.create_memory(
                    MemoryItemCreate(
                        type=MemoryType.EPISODIC,
                        content=f"User: {prompt}\nNova: {response_text}",
                        tags=["conversation", f"user:{user_id}"],
                    )
                )
                await self.event_bus.publish(
                    TelemetryEvent(
                        event_type=EventType.MEMORY_CONSOLIDATION,
                        source_component="orchestrator",
                        payload={"category": "episodic", "stored": True},
                    )
                )
            except Exception as e:
                logger.warning("Failed storing memory in orchestrator: %s", e)

        # 6. Emit completion event
        await self.event_bus.publish(
            TelemetryEvent(
                event_type=EventType.THOUGHT_STEP,
                source_component="orchestrator",
                payload={
                    "stage": "query_completed",
                    "duration_seconds": duration,
                    "response_length": len(response_text),
                },
            )
        )

        return {
            "response": response_text,
            "memory_context": memory_context,
            "tool_results": tool_results,
            "duration_seconds": duration,
        }

    async def run_autonomous_cycle(self, topic: str = "general_research") -> Dict[str, Any]:
        """Execute a sequential multi-agent cognitive cycle on a topic."""
        if not self._initialized:
            await self.initialize()

        await self.event_bus.publish(
            TelemetryEvent(
                event_type=EventType.AGENT_ROLE_TURN,
                source_component="orchestrator",
                payload={"action": "start_sequential_pipeline", "topic": topic},
            )
        )

        pipeline_result = await self.cognitive_coordinator.run(
            claim=topic,
        )

        await self.event_bus.publish(
            TelemetryEvent(
                event_type=EventType.AGENT_ROLE_TURN,
                source_component="orchestrator",
                payload={
                    "action": "completed_sequential_pipeline",
                    "status": "success" if pipeline_result.success else "failed",
                    "duration_ms": pipeline_result.telemetry.total_duration_ms,
                },
            )
        )

        return {
            "status": "success" if pipeline_result.success else "failed",
            "duration_ms": pipeline_result.telemetry.total_duration_ms,
            "final_state": pipeline_result.final_state.value,
            "final_confidence": pipeline_result.final_confidence,
            "synthesis": getattr(pipeline_result.handoff.verification, "synthesis_summary", ""),
        }

    def get_status(self) -> Dict[str, Any]:
        """Return runtime status snapshot."""
        return {
            "initialized": self._initialized,
            "running": self._running,
            "uptime_seconds": time.time() - self._start_time,
            "model_name": getattr(self.provider, "model_name", "MockProvider"),
            "memory_attached": self.memory_store is not None,
            "tools_registered": len(self.tool_registry.list_tools()),
            "events_recorded": len(self.event_bus._history),
        }
