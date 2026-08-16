"""Abstract Base Class for Model Providers in Project NOVA."""

from abc import ABC, abstractmethod
from typing import AsyncIterator, Optional
from types import TracebackType

from nova.model.schemas import (
    GenerationRequest,
    GenerationResult,
    HealthStatus,
    ModelInfo,
)


class ModelProvider(ABC):
    """Abstract interface defining the generation contract for all model providers.

    NOTE: Embeddings are intentionally decoupled and MUST NOT be attached to this class.
    Embedding models adhere to a dedicated Vector/Embedding provider interface in Phase 2.
    """

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Return the default model name configured for this provider."""
        pass

    @abstractmethod
    async def generate(self, request: GenerationRequest) -> GenerationResult:
        """Execute a full prompt completion request and return structured GenerationResult.

        Args:
            request: Validated GenerationRequest payload.

        Returns:
            GenerationResult containing generated text, token usage, and timing metrics.

        Raises:
            ModelProviderError: When connection, timeout, or backend errors occur.
        """
        pass

    @abstractmethod
    async def stream(self, request: GenerationRequest) -> AsyncIterator[str]:
        """Execute a streaming prompt completion yielding token deltas sequentially.

        Args:
            request: Validated GenerationRequest payload.

        Yields:
            Token text deltas as strings.

        Raises:
            ModelProviderError: When connection, timeout, or streaming errors occur.
        """
        pass

    @abstractmethod
    async def health(self) -> HealthStatus:
        """Check provider backend health and connectivity.

        Returns:
            HealthStatus indicating operational state and latency.
        """
        pass

    @abstractmethod
    async def model_info(self) -> ModelInfo:
        """Retrieve model metadata, architecture family, parameter size, and quantization.

        Returns:
            ModelInfo populated with model details.
        """
        pass

    def set_model_name(self, model_name: str) -> None:
        """Update active default model name atomically for zero-downtime hot-reloading."""
        if hasattr(self, "_model_name"):
            self._model_name = model_name

    async def close(self) -> None:
        """Clean up network sessions, client connection pools, and resources."""
        pass

    async def __aenter__(self) -> "ModelProvider":
        return self

    async def __aexit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Optional[TracebackType],
    ) -> None:
        await self.close()
