"""NovaAgent orchestrator enforcing decoupled Identity -> ContextBuilder -> ModelProvider architecture."""

import asyncio
from types import TracebackType
from typing import Any, AsyncIterator, Dict, List, Optional

from nova.agent.context import ContextBuilder
from nova.agent.schemas import AgentResponse, ChatMessage
from nova.identity.manager import IdentityManager
from nova.model.provider import ModelProvider
from nova.memory.recall import RecallReport, local_provider, recall
from nova.model.schemas import HealthStatus, ModelInfo


class NovaAgent:
    """Core cognitive agent orchestrator with strict boundary isolation."""

    def __init__(
        self,
        provider: ModelProvider,
        identity_manager: Optional[IdentityManager] = None,
        context_builder: Optional[ContextBuilder] = None,
    ) -> None:
        self._provider = provider
        self._identity = identity_manager or IdentityManager()
        self._context_builder = context_builder or ContextBuilder(self._identity)

    @property
    def identity(self) -> IdentityManager:
        """Access the agent's immutable identity manager."""
        return self._identity

    @property
    def context_builder(self) -> ContextBuilder:
        """Access the context assembly builder."""
        return self._context_builder

    @property
    def provider(self) -> ModelProvider:
        """Access the underlying model provider abstraction."""
        return self._provider

    async def research_context(
        self, message: str, history: Optional[List[ChatMessage]], *, enabled: bool = True,
    ) -> RecallReport:
        previous = next((m.content for m in reversed(history or []) if m.role == "user"), "")
        return await recall(message, previous_user=previous, enabled=enabled and local_provider(self.provider))

    async def generate(
        self,
        message: str,
        history: Optional[List[ChatMessage]] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        model_name: Optional[str] = None,
        extra_options: Optional[Dict[str, Any]] = None,
        *,
        research: RecallReport | None = None,
    ) -> AgentResponse:
        """Generate a complete assistant response synchronously."""
        if research is None:
            research = await self.research_context(message, history)
        request = self._context_builder.build_generation_request(
            user_input=research.augment(message),
            history=history,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            model_name=model_name,
            extra_options=extra_options,
        )

        try:
            result = await self._provider.generate(request)
            return AgentResponse(
                text=result.text,
                model_name=result.model_name,
                usage=result.usage,
                timing=result.timing,
                finish_reason=result.finish_reason,
                metadata={**result.metadata, "recall": research.model_dump(mode="json")},
            )
        except asyncio.CancelledError:
            # Propagate task cancellation cleanly
            raise

    async def stream(
        self,
        message: str,
        history: Optional[List[ChatMessage]] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        model_name: Optional[str] = None,
        extra_options: Optional[Dict[str, Any]] = None,
        *,
        research: RecallReport | None = None,
    ) -> AsyncIterator[str]:
        """Stream assistant response tokens incrementally."""
        if research is None:
            research = await self.research_context(message, history)
        request = self._context_builder.build_generation_request(
            user_input=research.augment(message),
            history=history,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            model_name=model_name,
            extra_options=extra_options,
        )

        try:
            async for token_delta in self._provider.stream(request):
                yield token_delta
        except asyncio.CancelledError:
            raise

    async def health(self) -> HealthStatus:
        """Perform health introspection on the underlying model provider."""
        return await self._provider.health()

    async def model_info(self) -> ModelInfo:
        """Retrieve model metadata."""
        return await self._provider.model_info()

    async def close(self) -> None:
        """Close provider resources."""
        await self._provider.close()

    async def __aenter__(self) -> "NovaAgent":
        return self

    async def __aexit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Optional[TracebackType],
    ) -> None:
        await self.close()
