"""Deterministic Mock Model Provider for fast, hermetic testing."""

import asyncio
import time
from typing import AsyncIterator, Callable, Dict, Optional, Union

from nova.model.exceptions import ModelProviderError
from nova.model.provider import ModelProvider
from nova.model.schemas import (
    GenerationRequest,
    GenerationResult,
    HealthStatus,
    ModelInfo,
    TimingMetrics,
    TokenUsage,
)


class MockProvider(ModelProvider):
    """Hermetic, deterministic provider implementation for unit testing without GPU/network."""

    def __init__(
        self,
        model_name: str = "mock-dolphin-3b",
        default_response: str = "This is a deterministic mock response from MockProvider.",
        response_mapping: Optional[Dict[str, str]] = None,
        custom_generator: Optional[Callable[[GenerationRequest], str]] = None,
        simulated_latency_s: float = 0.0,
        simulated_stream_delay_s: float = 0.0,
        error_to_raise: Optional[Exception] = None,
    ) -> None:
        self._model_name = model_name
        self.default_response = default_response
        self.response_mapping = response_mapping or {}
        self.custom_generator = custom_generator
        self.simulated_latency_s = simulated_latency_s
        self.simulated_stream_delay_s = simulated_stream_delay_s
        self.error_to_raise = error_to_raise
        self.is_closed = False

    @property
    def model_name(self) -> str:
        return self._model_name

    def set_model_name(self, model_name: str) -> None:
        """Update mock model name."""
        self._model_name = model_name

    def _resolve_response(self, request: GenerationRequest) -> str:
        if self.error_to_raise is not None:
            raise self.error_to_raise

        if self.custom_generator is not None:
            return self.custom_generator(request)

        for key, resp in self.response_mapping.items():
            if key.lower() in request.prompt.lower():
                return resp

        return self.default_response


    async def generate(self, request: GenerationRequest) -> GenerationResult:
        """Generate response deterministically with accurate token and timing accounting."""
        start_time = time.perf_counter()

        if self.simulated_latency_s > 0:
            await asyncio.sleep(self.simulated_latency_s)

        response_text = self._resolve_response(request)
        duration_ms = (time.perf_counter() - start_time) * 1000.0

        # Rough token approximation (1 token ~= 4 chars or 0.75 words)
        prompt_tokens = max(1, len(request.prompt.split()))
        completion_tokens = max(1, len(response_text.split()))
        total_tokens = prompt_tokens + completion_tokens

        tokens_per_sec = (completion_tokens / (duration_ms / 1000.0)) if duration_ms > 0 else 0.0

        return GenerationResult(
            text=response_text,
            model_name=request.model_name or self._model_name,
            usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
            ),
            timing=TimingMetrics(
                time_to_first_token_ms=self.simulated_latency_s * 1000.0 if self.simulated_latency_s > 0 else 1.0,
                total_duration_ms=round(duration_ms, 2),
                tokens_per_second=round(tokens_per_sec, 2),
            ),
            finish_reason="stop",
            metadata={"provider": "mock", "is_deterministic": True},
        )

    async def stream(self, request: GenerationRequest) -> AsyncIterator[str]:
        """Stream response tokens sequentially with optional simulated delay."""
        response_text = self._resolve_response(request)
        words = response_text.split(" ")

        for i, word in enumerate(words):
            chunk = word if i == 0 else " " + word
            if self.simulated_stream_delay_s > 0:
                await asyncio.sleep(self.simulated_stream_delay_s)
            yield chunk

    async def health(self) -> HealthStatus:
        """Return healthy status for mock backend."""
        if self.error_to_raise is not None:
            return HealthStatus(
                healthy=False,
                provider_name="MockProvider",
                model_name=self._model_name,
                latency_ms=0.0,
                message=str(self.error_to_raise),
            )
        return HealthStatus(
            healthy=True,
            provider_name="MockProvider",
            model_name=self._model_name,
            latency_ms=0.1,
            message="MockProvider operational.",
        )

    async def model_info(self) -> ModelInfo:
        """Return introspection details for mock model."""
        if self.error_to_raise is not None:
            raise self.error_to_raise

        return ModelInfo(
            model_name=self._model_name,
            parameter_size="3.09B",
            quantization="Q4_K_M",
            context_length=4096,
            family="mock_qwen2",
            metadata={"mock": True},
        )

    async def close(self) -> None:
        """Mark mock provider as closed."""
        self.is_closed = True
