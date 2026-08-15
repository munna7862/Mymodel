"""Pydantic schemas for the FastAPI REST and WebSocket boundary contracts."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

from nova.agent.schemas import ChatMessage
from nova.model.schemas import HealthStatus, TimingMetrics, TokenUsage


class ChatRequest(BaseModel):
    """Payload for POST /api/v1/chat endpoint."""

    message: str = Field(..., min_length=1, max_length=32768, description="User prompt message.")
    history: Optional[List[ChatMessage]] = Field(
        default=None,
        description="Prior conversational history turns.",
    )
    stream: bool = Field(
        default=False,
        description="Whether to stream response tokens via Server-Sent Events (SSE).",
    )
    temperature: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=2.0,
        description="Optional sampling temperature override.",
    )
    max_tokens: Optional[int] = Field(
        default=None,
        gt=0,
        le=4096,
        description="Optional maximum completion token limit.",
    )
    top_p: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Optional top-p nucleus sampling override.",
    )

    @field_validator("message")
    @classmethod
    def validate_message_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Message cannot be empty or whitespace only.")
        return v


class ChatResponse(BaseModel):
    """Payload returned by synchronous POST /api/v1/chat."""

    response: str = Field(..., description="Generated assistant message text.")
    model: str = Field(..., description="Model identifier used for inference.")
    usage: TokenUsage = Field(default_factory=TokenUsage, description="Token consumption metrics.")
    timing: TimingMetrics = Field(default_factory=TimingMetrics, description="Latency and performance metrics.")
    finish_reason: Optional[str] = Field(default="stop", description="Reason for generation termination.")


class HealthResponse(BaseModel):
    """Payload returned by GET /api/v1/health."""

    status: str = Field(..., description="Overall service status (e.g. 'healthy' or 'degraded').")
    provider_health: HealthStatus = Field(..., description="Underlying model provider health.")
    uptime_seconds: float = Field(..., ge=0.0, description="Server uptime in seconds.")


class StatusResponse(BaseModel):
    """Payload returned by GET /api/v1/status."""

    agent_name: str = Field(..., description="Configured agent name.")
    agent_version: str = Field(..., description="Configured agent version.")
    uptime_seconds: float = Field(..., ge=0.0, description="Server uptime in seconds.")
    active_model: str = Field(..., description="Configured default model name.")
    is_ready: bool = Field(default=True, description="Whether agent is ready for inference requests.")


class IdentityCardResponse(BaseModel):
    """Payload returned by GET /api/v1/identity."""

    name: str = Field(..., description="Agent name.")
    version: str = Field(..., description="Identity semantic version.")
    description: str = Field(..., description="Identity summary.")
    traits: List[str] = Field(default_factory=list, description="Active cognitive traits.")
    principles_count: int = Field(..., ge=1, description="Number of governing principles.")
    communication_style: str = Field(..., description="Primary tone of communication.")


class ErrorDetail(BaseModel):
    """Structured inner error payload."""

    code: str = Field(..., description="Machine-readable error classification code.")
    message: str = Field(..., description="Human-readable error description.")
    details: Optional[Any] = Field(default=None, description="Optional diagnostic details.")


class APIErrorResponse(BaseModel):
    """Standardized error contract for all API responses."""

    success: bool = Field(default=False, description="Always false for error responses.")
    error: ErrorDetail = Field(..., description="Error detail container.")
    status_code: int = Field(..., ge=400, le=599, description="HTTP status code.")
