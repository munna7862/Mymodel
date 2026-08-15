# API Contracts — Sprint 10: Dream Reflection & Hypothesis Queue

## Module Overview
This document specifies the authoritative interface contracts and Pydantic schemas for the Dream Reflection Consolidator (`src/nova/dreams/consolidator.py`) and the Hypothesis Verification Queue (`src/nova/learning/hypothesis_queue.py`).

---

## 1. Dream Reflection Consolidator API

### `ReflectionPattern` Schema
```python
class ReflectionPattern(BaseModel):
    pattern_id: str = Field(default_factory=..., description="Unique pattern identifier.")
    pattern_type: str = Field(..., description="Pattern classification (INVARIANT, DIVERGENCE, etc.).")
    description: str = Field(..., min_length=1, description="Detailed description.")
    significance: float = Field(default=0.5, ge=0.0, le=1.0, description="Significance score.")
    supporting_step_indices: List[int] = Field(default_factory=list, description="Step indices.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadata dictionary.")
```

### `CandidateExplanation` Schema
```python
class CandidateExplanation(BaseModel):
    explanation_id: str = Field(default_factory=..., description="Unique explanation identifier.")
    question: str = Field(..., min_length=1, description="Unresolved question addressed.")
    explanation: str = Field(..., min_length=1, description="Synthesized candidate explanation.")
    confidence: float = Field(default=0.35, ge=0.0, le=1.0, description="Confidence baseline.")
    assumptions: List[str] = Field(default_factory=list, description="Explicit assumptions.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadata dictionary.")
```

### `DreamReflectionReport` Schema
```python
class DreamReflectionReport(BaseModel):
    dream_id: str = Field(..., description="Origin dream ID.")
    scenario_title: str = Field(..., description="Title of simulation scenario.")
    patterns: List[ReflectionPattern] = Field(default_factory=list)
    unresolved_questions: List[str] = Field(default_factory=list)
    candidate_explanations: List[CandidateExplanation] = Field(default_factory=list)
    hypotheses: List[HypothesisCandidate] = Field(default_factory=list)
    has_actionable_hypotheses: bool = Field(default=False)
    reflection_summary: str = Field(..., description="Summary narrative.")
    tokens_used: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=...)
```

### `DreamReflectionConsolidator` Methods
- `async def reflect_on_simulation(simulation: SimulationResult, parent_memory_refs: Optional[Sequence[str]] = None, config_override: Optional[ConsolidatorConfig] = None) -> DreamReflectionReport`
  - Evaluates simulation informativeness.
  - If uninformative, returns empty hypotheses with `has_actionable_hypotheses = False`.
  - Otherwise synthesizes 1–3 candidate hypotheses preserving provenance and initial low confidence (~0.35).

---

## 2. Hypothesis Verification Queue API

### `QueuePriority` and `QueueStatus` Enums
```python
class QueuePriority(str, Enum):
    CRITICAL = "CRITICAL"  # Weight: 4
    HIGH = "HIGH"          # Weight: 3
    MEDIUM = "MEDIUM"      # Weight: 2
    LOW = "LOW"            # Weight: 1

class QueueStatus(str, Enum):
    PENDING = "PENDING"
    IN_VERIFICATION = "IN_VERIFICATION"
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
```

### `QueueItem` Schema
```python
class QueueItem(BaseModel):
    item_id: str = Field(default_factory=..., description="Unique queue entry ID.")
    hypothesis: HypothesisCandidate = Field(..., description="Hypothesis candidate payload.")
    priority: QueuePriority = Field(default=QueuePriority.MEDIUM)
    status: QueueStatus = Field(default=QueueStatus.PENDING)
    assigned_worker: Optional[str] = Field(default=None)
    enqueued_at: datetime = Field(default_factory=...)
    updated_at: datetime = Field(default_factory=...)
    verification_attempts: int = Field(default=0, ge=0)
    resolution_notes: Optional[str] = Field(default=None)
    is_verified: bool = Field(default=False)
    metadata: Dict[str, Any] = Field(default_factory=dict)
```

### `HypothesisQueue` Methods
- `async def enqueue(hypothesis: HypothesisCandidate, priority: Optional[QueuePriority] = None, metadata: Optional[Dict[str, Any]] = None) -> QueueItem`
- `async def enqueue_batch(hypotheses: Sequence[HypothesisCandidate], priority: Optional[QueuePriority] = None) -> List[QueueItem]`
- `async def dequeue(worker_id: Optional[str] = None) -> Optional[QueueItem]`
- `async def dequeue_batch(batch_size: int = 5, worker_id: Optional[str] = None) -> List[QueueItem]`
- `async def resolve_item(item_id: str, verified: bool, resolution_notes: str = "", metadata: Optional[Dict[str, Any]] = None) -> QueueItem`
- `async def release_item(item_id: str) -> QueueItem`
- `async def get_item(item_id: str) -> Optional[QueueItem]`
- `async def list_items(filter_spec: Optional[QueueFilter] = None) -> List[QueueItem]`
- `async def get_stats() -> QueueStats`
- `async def prune_expired(max_age_seconds: Optional[float] = None) -> int`
- `async def clear() -> None`
