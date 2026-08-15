"""Pydantic schemas for model provider request and response boundaries."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator


class GenerationRequest(BaseModel):
    """Input contract for generation and streaming requests."""

    prompt: str = Field(..., min_length=1, description="Primary prompt text for generation.")
    system: Optional[str] = Field(default=None, description="Optional system prompt / persona context.")
    model_name: Optional[str] = Field(default=None, description="Optional target model override.")
    max_tokens: Optional[int] = Field(
        default=2048,
        gt=0,
        le=4096,
        description="Maximum number of new tokens to generate.",
    )
    temperature: float = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        description="Sampling temperature for generation randomness.",
    )
    top_p: float = Field(
        default=0.9,
        ge=0.0,
        le=1.0,
        description="Top-p nucleus sampling threshold.",
    )
    stop_sequences: List[str] = Field(
        default_factory=list,
        description="List of token sequences that will halt generation.",
    )
    extra_options: Dict[str, Any] = Field(
        default_factory=dict,
        description="Vendor-specific parameters passed directly to engine options.",
    )

    @field_validator("prompt")
    @classmethod
    def validate_prompt_not_whitespace(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Prompt cannot be empty or whitespace only.")
        return v


class TokenUsage(BaseModel):
    """Token accounting contract."""

    prompt_tokens: int = Field(default=0, ge=0, description="Tokens in input prompt.")
    completion_tokens: int = Field(default=0, ge=0, description="Tokens generated in output.")
    total_tokens: int = Field(default=0, ge=0, description="Total tokens processed.")


class TimingMetrics(BaseModel):
    """Inference timing and throughput performance contract."""

    time_to_first_token_ms: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Time in milliseconds to stream first output token.",
    )
    total_duration_ms: float = Field(
        default=0.0,
        ge=0.0,
        description="Total end-to-end generation duration in milliseconds.",
    )
    tokens_per_second: float = Field(
        default=0.0,
        ge=0.0,
        description="Generation throughput in tokens per second.",
    )


class GenerationResult(BaseModel):
    """Output contract for full text generation."""

    text: str = Field(..., description="Completed generation text.")
    model_name: str = Field(..., description="Name of model that produced the output.")
    usage: TokenUsage = Field(default_factory=TokenUsage, description="Token usage statistics.")
    timing: TimingMetrics = Field(default_factory=TimingMetrics, description="Timing and latency performance.")
    finish_reason: Optional[str] = Field(default="stop", description="Reason for generation termination.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Raw engine response metadata.")


class HealthStatus(BaseModel):
    """Health check contract for model provider."""

    healthy: bool = Field(..., description="Whether the provider backend is operational.")
    provider_name: str = Field(..., description="Class or identifier of the provider.")
    model_name: str = Field(..., description="Active target model identifier.")
    latency_ms: Optional[float] = Field(default=None, ge=0.0, description="Health ping latency.")
    message: Optional[str] = Field(default=None, description="Diagnostic or error details.")


class ModelInfo(BaseModel):
    """Introspection metadata for model provider."""

    model_name: str = Field(..., description="Exact model name/tag.")
    parameter_size: Optional[str] = Field(default=None, description="Reported model parameter size (e.g. 3.09B).")
    quantization: Optional[str] = Field(default=None, description="Quantization scheme (e.g. Q4_K_M).")
    context_length: Optional[int] = Field(default=None, ge=1, description="Context window size in tokens.")
    family: Optional[str] = Field(default=None, description="Model architecture family (e.g. qwen2).")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional vendor metadata.")
