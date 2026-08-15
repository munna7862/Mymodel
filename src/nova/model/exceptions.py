"""Model provider centralized exceptions and error contracts."""

from typing import Optional


class ModelProviderError(Exception):
    """Base exception for all model provider errors."""

    def __init__(
        self,
        message: str,
        code: str = "MODEL_PROVIDER_ERROR",
        status_code: Optional[int] = None,
        original_error: Optional[BaseException] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.original_error = original_error

    def to_dict(self) -> dict[str, object]:
        """Return standardized human-readable error contract dictionary."""
        return {
            "success": False,
            "error": self.message,
            "code": self.code,
            "statusCode": self.status_code or 500,
        }


class ModelConnectionError(ModelProviderError):
    """Raised when the provider endpoint cannot be reached or drops connection."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = 503,
        original_error: Optional[BaseException] = None,
    ) -> None:
        super().__init__(
            message=message,
            code="MODEL_CONNECTION_ERROR",
            status_code=status_code,
            original_error=original_error,
        )


class ModelTimeoutError(ModelProviderError):
    """Raised when generation or streaming exceeds timeout thresholds."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = 504,
        original_error: Optional[BaseException] = None,
    ) -> None:
        super().__init__(
            message=message,
            code="MODEL_TIMEOUT_ERROR",
            status_code=status_code,
            original_error=original_error,
        )


class ModelStreamError(ModelProviderError):
    """Raised when streaming encounters malformed deltas or unexpected closure."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = 502,
        original_error: Optional[BaseException] = None,
    ) -> None:
        super().__init__(
            message=message,
            code="MODEL_STREAM_ERROR",
            status_code=status_code,
            original_error=original_error,
        )


class ModelConfigurationError(ModelProviderError):
    """Raised when model provider configuration or requested model is invalid."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = 400,
        original_error: Optional[BaseException] = None,
    ) -> None:
        super().__init__(
            message=message,
            code="MODEL_CONFIGURATION_ERROR",
            status_code=status_code,
            original_error=original_error,
        )
