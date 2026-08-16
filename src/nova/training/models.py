"""Pydantic domain models and schemas for DPO Alignment, Hot-Reloading & Canary Telemetry."""

from __future__ import annotations

import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field, field_validator


class RollbackTriggerCondition(str, Enum):
    """Conditions triggering an automated rollback."""
    LATENCY_SPIKE = "LATENCY_SPIKE"
    ERROR_RATE_EXCEEDED = "ERROR_RATE_EXCEEDED"
    BENCHMARK_REGRESSION = "BENCHMARK_REGRESSION"
    MANUAL_TRIGGER = "MANUAL_TRIGGER"


class DPOPreferencePair(BaseModel):
    """Direct Preference Optimization pair schema conforming to TRL/DPO standards."""
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: f"pair_{uuid.uuid4().hex[:8]}")
    prompt: str = Field(..., min_length=1, description="Context, question, or user instruction.")
    chosen: str = Field(..., min_length=1, description="Preferred, verified, or corrected response.")
    rejected: str = Field(..., min_length=1, description="Erroneous, suboptimal, or flawed response.")
    source: str = Field(default="error_journal", description="Origin of preference pair (e.g., error_journal, human_correction, self_reflection).")
    margin_score: Optional[float] = Field(default=None, description="Calculated reward margin or quality score delta.")
    created_at_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("prompt", "chosen", "rejected")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Preference text must not be empty or whitespace only.")
        return cleaned


class DPODatasetConfig(BaseModel):
    """Configuration for preference pair filtering, scrubbing, and dataset generation."""
    model_config = ConfigDict(extra="forbid")

    max_prompt_length: int = Field(default=2048, ge=1)
    max_response_length: int = Field(default=2048, ge=1)
    min_length_ratio: float = Field(default=0.1, ge=0.0, description="Minimum length ratio between chosen and rejected to avoid extreme skew.")
    max_length_ratio: float = Field(default=10.0, ge=1.0, description="Maximum length ratio between chosen and rejected.")
    filter_identical: bool = Field(default=True, description="Filter pairs where chosen == rejected.")
    sanitize_injections: bool = Field(default=True, description="Scrub prompt injection tokens.")
    train_split_ratio: float = Field(default=0.9, ge=0.5, le=0.99)


class DPOTrainingConfig(BaseModel):
    """Configuration for 4-bit DPO Fine-Tuning under VRAM guardrails."""
    model_config = ConfigDict(extra="forbid")

    base_model_name_or_path: str = Field(default="nchapman/dolphin3.0-qwen2.5:3b")
    output_dir: str = Field(default="models/dpo_adapter")
    beta: float = Field(default=0.1, ge=0.01, le=1.0, description="DPO temperature parameter controlling reference policy divergence.")
    learning_rate: float = Field(default=5e-5, gt=0.0)
    epochs: int = Field(default=3, ge=1)
    batch_size: int = Field(default=1, ge=1)
    gradient_accumulation_steps: int = Field(default=4, ge=1)
    max_vram_gb: float = Field(default=4.0, ge=1.0, description="Hardware limit to prevent CUDA OOM.")
    use_4bit: bool = Field(default=True)
    lora_r: int = Field(default=16, ge=1)
    lora_alpha: int = Field(default=32, ge=1)
    lora_dropout: float = Field(default=0.05, ge=0.0, le=0.5)
    warmup_ratio: float = Field(default=0.1, ge=0.0, le=0.5)


class DPOTrainingMetrics(BaseModel):
    """Metrics emitted during DPO optimization step."""
    step: int
    epoch: int
    loss: float
    chosen_reward: float
    rejected_reward: float
    reward_margin: float
    kl_divergence: float
    vram_used_gb: float
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


class ModelfileConfig(BaseModel):
    """Configuration for generating an Ollama Modelfile."""
    model_config = ConfigDict(extra="forbid")

    base_model: str = Field(..., min_length=1)
    adapter_path: Optional[str] = None
    system_prompt: Optional[str] = None
    parameters: Dict[str, Any] = Field(default_factory=dict)
    template: Optional[str] = None


class HotReloadResult(BaseModel):
    """Result of an asynchronous Ollama hot-reload operation."""
    success: bool
    model_tag: str
    probe_latency_ms: float = 0.0
    error: Optional[str] = None
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    details: Dict[str, Any] = Field(default_factory=dict)


class CanaryProbeMetrics(BaseModel):
    """Telemetry captured from a single canary health probe."""
    probe_id: str = Field(default_factory=lambda: f"probe_{uuid.uuid4().hex[:8]}")
    model_tag: str
    ttft_ms: float = Field(ge=0.0, description="Time To First Token in milliseconds.")
    tokens_per_sec: float = Field(ge=0.0)
    total_latency_ms: float = Field(ge=0.0)
    error_occurred: bool = False
    error_message: Optional[str] = None
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


class CanarySummary(BaseModel):
    """Aggregated status and rolling metrics for active canary model."""
    model_tag: str
    total_probes: int
    avg_ttft_ms: float
    avg_tokens_per_sec: float
    avg_latency_ms: float
    error_rate: float
    baseline_latency_ms: float
    latency_spike_pct: float
    status: str = "healthy"
    last_evaluated_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


class RollbackResult(BaseModel):
    """Result of an automated or manual model rollback execution."""
    success: bool
    from_version: str
    to_version: str
    reason: str
    condition: RollbackTriggerCondition
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    metadata: Dict[str, Any] = Field(default_factory=dict)
