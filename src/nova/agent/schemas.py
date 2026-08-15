"""Schemas for Agent context, messages, and responses."""

import time
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from nova.model.schemas import TimingMetrics, TokenUsage


class ChatMessage(BaseModel):
    """A single turn in a conversational history."""

    role: Literal["system", "user", "assistant"] = Field(
        ...,
        description="Role of the message sender.",
    )
    content: str = Field(..., min_length=1, description="Message text content.")
    timestamp: float = Field(
        default_factory=time.time,
        description="Unix epoch timestamp when the message was recorded.",
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Optional metadata associated with the message turn.",
    )

    @field_validator("content")
    @classmethod
    def validate_content_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Message content cannot be whitespace only.")
        return v


class AgentResponse(BaseModel):
    """Structured response from the NovaAgent generation pipeline."""

    text: str = Field(..., description="Generated assistant response text.")
    model_name: str = Field(..., description="Underlying model that produced the output.")
    usage: TokenUsage = Field(default_factory=TokenUsage, description="Token consumption metrics.")
    timing: TimingMetrics = Field(default_factory=TimingMetrics, description="Execution and latency metrics.")
    finish_reason: Optional[str] = Field(default="stop", description="Generation completion reason.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Pipeline response metadata.")
