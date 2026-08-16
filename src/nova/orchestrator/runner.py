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
from nova.tools.policy import ToolPolicyEngine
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
        self.memory_store = memory_store or SQLiteMemoryStore(
            db_url="sqlite+aiosqlite:///data/memory/nova_memory.db"
        )
        self.retrieval_engine = retrieval_engine
        self.tool_registry = tool_registry or ToolRegistry()
        self.tool_policy = tool_policy or ToolPolicyEngine()
        self.event_bus = event_bus or EventBus()
        self.cognitive_coordinator = SequentialCognitiveCoordinator(model_provider=self.provider)

        self._conversation_history: List[Dict[str, str]] = []
        self._initialized = False
        self._running = False
        self._start_time = time.time()

    async def initialize(self) -> None:
        """Initialize all subsystems and emit system status event."""
        if self._initialized:
            return

        if self.memory_store is not None:
            try:
                await self.memory_store.initialize()
            except Exception as e:
                logger.warning("Could not initialize memory_store in orchestrator: %s", e)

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

    def update_model(self, model_name: str) -> None:
        """Atomically hot-swap the active model pointer across provider and cognitive agents."""
        logger.info("Hot-swapping active model pointer in NovaOrchestrator to '%s'", model_name)
        if hasattr(self.provider, "set_model_name"):
            self.provider.set_model_name(model_name)
        elif hasattr(self.provider, "_model_name"):
            self.provider._model_name = model_name

        if hasattr(self.cognitive_coordinator, "model_provider"):
            if hasattr(self.cognitive_coordinator.model_provider, "set_model_name"):
                self.cognitive_coordinator.model_provider.set_model_name(model_name)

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

        # 1. Retrieve relevant memory context from SQLite store or Hybrid engine
        memory_context: List[str] = []
        if self.retrieval_engine is not None:
            try:
                results = await self.retrieval_engine.retrieve(prompt, limit=5)
                memory_context = [r.memory_item.content for r in results]
            except Exception as e:
                logger.warning("Retrieval error in orchestrator: %s", e)
        elif self.memory_store is not None:
            try:
                stopwords = {"what", "this", "that", "with", "from", "your", "have", "tell", "show", "know", "about", "which", "where", "when", "does", "will", "is", "our", "are"}
                clean_prompt = prompt.lower().replace("?", " ").replace(".", " ").replace(",", " ")
                keywords = [w.strip() for w in clean_prompt.split() if len(w.strip()) >= 3 and w.strip() not in stopwords]
                
                found_items = []
                for kw in keywords[:4]:
                    items = await self.memory_store.query(search_query=kw, limit=4)
                    found_items.extend(items)

                # Also retrieve latest episodic records for recent context across restarts
                recent_items = await self.memory_store.query(limit=6, order_by="created_at", order_desc=True)
                found_items.extend(recent_items)

                seen = set()
                for item in found_items:
                    if item.id not in seen and item.content:
                        seen.add(item.id)
                        memory_context.append(item.content)
            except Exception as e:
                logger.warning("Direct memory query error: %s", e)

        # 2. Emit start event
        await self.event_bus.publish(
            TelemetryEvent(
                event_type=EventType.THOUGHT_STEP,
                source_component="orchestrator",
                payload={"stage": "query_start", "prompt": prompt, "user_id": user_id},
            )
        )

        # 3. Format Prompt with dialogue history and retrieved long-term context
        system_prompt = self.identity_manager.render_system_prompt()
        if memory_context:
            system_prompt += "\n\nRetrieved Long-Term Knowledge & Memory Records:\n" + "\n".join(f"- {c}" for c in memory_context[:6])

        prompt_parts: List[str] = []
        if memory_context:
            prompt_parts.append(
                "Relevant Memory Context:\n" + "\n".join(f"- {c}" for c in memory_context[:6])
            )
        if self._conversation_history:
            recent_turns = self._conversation_history[-6:]
            dialogue_snippet = "\n".join(f"{t['role'].capitalize()}: {t['content']}" for t in recent_turns)
            prompt_parts.append(f"Recent Conversation:\n{dialogue_snippet}")

        prompt_parts.append(f"User: {prompt}")
        full_prompt = "\n\n".join(prompt_parts)

        gen_result = await self.provider.generate(
            GenerationRequest(
                prompt=full_prompt,
                system_prompt=system_prompt,
            )
        )
        response_text = gen_result.text

        # Append to active in-session conversation history
        self._conversation_history.append({"role": "user", "content": prompt})
        self._conversation_history.append({"role": "assistant", "content": response_text})

        # 4. Tool execution check (mock or real if tool requested)
        tool_results: List[Dict[str, Any]] = []
        if with_tools and "tool:" in response_text.lower():
            pass

        duration = time.time() - start_t

        # 5. Store conversation in memory if engine present
        if self.memory_store is not None:
            try:
                await self.memory_store.create(
                    MemoryItemCreate(
                        type=MemoryType.EPISODIC,
                        content=f"User: {prompt}\nNova: {response_text}",
                        importance=0.8,
                        confidence=1.0,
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
