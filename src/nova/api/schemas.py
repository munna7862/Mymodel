"""Pydantic schemas for the FastAPI REST and WebSocket boundary contracts."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

from nova.agent.schemas import ChatMessage
from nova.learning.research import ResearchReport
from nova.memory.recall import RecallReport
from nova.memory.refresh import RefreshSummary
from nova.search.live import Engine, WebTrace
from nova.model.schemas import HealthStatus, TimingMetrics, TokenUsage


class ChatRequest(BaseModel):
    """Payload for POST /api/v1/chat endpoint."""

    message: str = Field(..., min_length=1, max_length=32768, description="User prompt message.")
    use_memory: bool = Field(default=True, strict=True, description="Recall verified research for this turn.")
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
    recall: RecallReport = Field(default_factory=RecallReport)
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
    active_provider: str
    web_engine: Engine | None = None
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


class KnowledgeGraphNode(BaseModel):
    """Graph node representing an entity in the cognitive memory graph."""

    id: str = Field(..., description="Unique entity identifier.")
    label: str = Field(..., description="Display label or entity name.")
    entity_type: str = Field(default="concept", description="Entity category (e.g. concept, person, tool, memory, hypothesis).")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    valid_from: Optional[str] = Field(default=None, description="ISO timestamp for temporal validity start.")
    valid_until: Optional[str] = Field(default=None, description="ISO timestamp for temporal validity end (or None if current).")
    provenance: Optional[str] = Field(default=None, description="Source or memory provenance reference.")
    attributes: Dict[str, Any] = Field(default_factory=dict, description="Custom metadata attributes.")


class KnowledgeGraphEdge(BaseModel):
    """Graph edge representing a directed semantic relationship."""

    source: str = Field(..., description="Source node identifier.")
    target: str = Field(..., description="Target node identifier.")
    relation: str = Field(..., description="Semantic relation label (e.g. causes, related_to, part_of, contradicts).")
    weight: float = Field(default=1.0, ge=0.0, description="Relationship strength or weight.")
    attributes: Dict[str, Any] = Field(default_factory=dict, description="Custom relationship metadata.")


class KnowledgeGraphResponse(BaseModel):
    """Payload for GET /api/v1/graph."""

    nodes: List[KnowledgeGraphNode] = Field(default_factory=list, description="List of graph nodes.")
    edges: List[KnowledgeGraphEdge] = Field(default_factory=list, description="List of graph edges.")
    total_nodes: int = Field(..., ge=0, description="Total node count.")
    total_edges: int = Field(..., ge=0, description="Total edge count.")


class KnowledgeGraphSearchResponse(BaseModel):
    """Payload for GET /api/v1/graph/search."""

    nodes: List[KnowledgeGraphNode] = Field(default_factory=list, description="Matching subgraph nodes.")
    edges: List[KnowledgeGraphEdge] = Field(default_factory=list, description="Matching subgraph edges.")
    query: str = Field(..., description="Search query executed.")
    match_count: int = Field(..., ge=0, description="Number of matching nodes.")


class HardwareTelemetryResponse(BaseModel):
    """Payload for GET /api/v1/telemetry/hardware."""

    gpu_available: bool = Field(..., description="Whether NVIDIA CUDA GPU is detected and available.")
    device_name: str = Field(..., description="Hardware accelerator or processor name.")
    vram_allocated_mb: Optional[float] = Field(None, ge=0.0, description="Allocated VRAM in megabytes.")
    vram_reserved_mb: Optional[float] = Field(None, ge=0.0, description="Reserved VRAM in megabytes.")
    vram_total_mb: Optional[float] = Field(None, ge=0.0, description="Total available VRAM in megabytes.")
    vram_utilization_pct: Optional[float] = Field(None, ge=0.0, le=100.0, description="Percentage of VRAM in active use.")
    gpu_temperature_c: Optional[float] = Field(default=None, description="GPU die temperature in Celsius.")
    ram_used_gb: float = Field(..., ge=0.0, description="System RAM used in gigabytes.")
    ram_total_gb: float = Field(..., ge=0.0, description="Total system RAM in gigabytes.")
    ram_utilization_pct: float = Field(..., ge=0.0, le=100.0, description="System RAM utilization percentage.")
    cpu_utilization_pct: float = Field(..., ge=0.0, le=100.0, description="System CPU utilization percentage.")
    timestamp: float = Field(..., description="Timestamp of telemetry sample.")


class TrainingMetricPoint(BaseModel):
    """Single training step loss/perplexity data point."""

    step: int = Field(..., ge=0, description="Global training step number.")
    loss: float = Field(..., ge=0.0, description="Cross-entropy / DPO training loss value.")
    learning_rate: Optional[float] = Field(None, ge=0.0, description="Learning rate at this step.")
    validation_perplexity: Optional[float] = Field(default=None, description="Validation perplexity score if evaluated.")
    epoch: Optional[float] = Field(default=None, description="Current epoch progress.")
    timestamp: Optional[float] = None


class TrainingMetricsResponse(BaseModel):
    """Payload for GET /api/v1/training/metrics."""

    simulated: bool = False
    run_id: Optional[str] = None
    model_name: Optional[str] = None
    status: str = Field(..., description="Status of training run (e.g. 'idle', 'running', 'completed').")
    total_steps: int = Field(..., ge=0, description="Target total training steps.")
    current_step: int = Field(..., ge=0, description="Current global step.")
    metrics: List[TrainingMetricPoint] = Field(default_factory=list, description="Historical metric data points.")


class MissionLaunchRequest(BaseModel):
    """Payload for POST /api/v1/missions."""

    goal: str = Field(..., min_length=1, max_length=4096, description="Research or task goal for NovaAgent.")
    from_chat: bool = Field(default=False, strict=True, description="Protect a private chat handoff.")
    refresh: bool = Field(default=False, strict=True, description="Recheck previously verified research.")
    online: bool = Field(default=False, strict=True, description="Permit goal-derived searches for this mission.")
    max_steps: Optional[int] = Field(default=10, ge=1, le=50, description="Maximum ReAct plan steps.")
    interactive: Optional[bool] = Field(default=False, description="Whether human confirmation is required per step.")
    dry_run: Optional[bool] = Field(default=False, description="If true, plan is generated without tool execution.")

    @field_validator("goal")
    @classmethod
    def validate_goal_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Mission goal cannot be empty or whitespace.")
        return v


class MissionSummaryResponse(BaseModel):
    """Summary of a mission in GET /api/v1/missions."""

    mission_id: str = Field(..., description="Unique mission ID.")
    goal: str = Field(..., description="Target goal description.")
    status: str = Field(..., description="Mission lifecycle status (PLANNED, RUNNING, FINALIZING, COMPLETED, FAILED, STOPPED).")
    created_at: float = Field(..., description="Creation timestamp.")
    completed_at: Optional[float] = Field(default=None, description="Completion timestamp.")
    total_steps: int = Field(default=0, ge=0, description="Total planned DAG steps.")
    completed_steps: int = Field(default=0, ge=0, description="Completed steps.")


class MissionDetailResponse(BaseModel):
    """Detailed mission state in GET /api/v1/missions/{mission_id}."""

    mission_id: str = Field(..., description="Unique mission ID.")
    goal: str = Field(..., description="Target goal description.")
    status: str = Field(..., description="Mission lifecycle status.")
    created_at: float = Field(..., description="Creation timestamp.")
    completed_at: Optional[float] = Field(default=None, description="Completion timestamp.")
    steps: List[Dict[str, Any]] = Field(default_factory=list, description="Step-by-step DAG execution details.")
    sources: List[str] = Field(default_factory=list)
    artifacts: List[str] = Field(default_factory=list, description="Generated file paths and reports.")
    summary: Optional[str] = Field(default=None, description="Final synthesised research summary.")
    verification: ResearchReport | None = None
    web: WebTrace | None = None
    memories_saved: int | None = None
    refresh: bool = False
    changes: RefreshSummary | None = None


class MissionStopResponse(BaseModel):
    """Payload for POST /api/v1/missions/{mission_id}/stop."""

    mission_id: str = Field(..., description="Target mission ID.")
    status: str = Field(..., description="New mission status.")
    message: str = Field(..., description="Human-readable result message.")

