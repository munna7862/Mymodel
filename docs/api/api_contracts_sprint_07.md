# API Contracts & Schemas — Sprint 07: Autonomous Thought Engine & Structured Cycles

## 1. Domain Schemas

### `ThoughtCycleConfig`
```json
{
  "max_cycles": 5,
  "max_generated_tokens": 4000,
  "timeout_seconds": 30.0,
  "loop_detection_window": 3,
  "temperature": 0.7,
  "top_p": 0.9,
  "model_name": null,
  "persist_conclusions": true
}
```

### `ThoughtStage` (Enum)
- `seed`: Initial seed question or topic formulation.
- `retrieval`: Memory store query to retrieve grounded evidence.
- `hypothesis`: Initial structured hypothesis answering the focus question.
- `self_critique`: Critical analysis assessing assumptions and counter-evidence.
- `alternatives`: Exploring alternative or contrasting explanations.
- `evidence_assessment`: Weighing evidence and estimating confidence score [0.0 - 1.0].
- `next_question`: Formulating refined sub-question for next cycle if inconclusive.
- `conclusion`: Final synthesized conclusion when confident or cycle limit reached.

### `ThoughtTerminationReason` (Enum)
- `concluded`: Converged with sufficient evidence/confidence.
- `max_cycles_exceeded`: Reached max allowed cycle iterations without complete convergence.
- `token_budget_exceeded`: Global token limit consumed; tripped safety breaker.
- `timeout`: Wall-clock execution timeout reached.
- `loop_detected`: Repetitive reasoning state or oscillating hypothesis detected.
- `cancelled`: Asynchronous execution cancelled by caller.
- `error`: Unexpected exception during execution.

### `ThoughtEvidenceRef`
```json
{
  "memory_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "source": "memory_store",
  "content": "Server cluster latency spiked due to database connection pool exhaustion.",
  "relevance_score": 0.92,
  "verified": true
}
```

### `ThoughtConclusion`
```json
{
  "summary": "The latency spike was caused by unindexed queries blocking postgres worker threads.",
  "confidence": 0.88,
  "evidence_refs": [
    {
      "memory_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
      "source": "memory_store",
      "content": "Database pool exhaustion logged at 14:02 UTC.",
      "relevance_score": 0.95,
      "verified": true
    }
  ],
  "unresolved_questions": [],
  "metadata": {
    "concluded_in_cycle": 2
  }
}
```

### `ThoughtRecord`
```json
{
  "id": "c7a8b411-e63d-495a-b6b8-f0270a256ee9",
  "seed_prompt": "Investigate root cause of latency spike in payment service",
  "session_id": null,
  "created_at": "2026-08-15T13:30:00Z",
  "completed_at": "2026-08-15T13:30:04Z",
  "total_cycles": 2,
  "total_tokens_used": 640,
  "total_duration_ms": 4120.5,
  "termination_reason": "concluded",
  "steps": [
    {
      "stage": "seed",
      "cycle_index": 1,
      "output": "Investigate root cause of latency spike in payment service",
      "tokens_used": 0,
      "timing_ms": 0.0
    },
    {
      "stage": "retrieval",
      "cycle_index": 1,
      "output": "Retrieved 1 new evidence items. Total collected: 1",
      "tokens_used": 0,
      "timing_ms": 1.2
    },
    {
      "stage": "hypothesis",
      "cycle_index": 1,
      "output": "Database contention in payment processor led to request queue saturation.",
      "tokens_used": 160,
      "timing_ms": 1200.0
    },
    {
      "stage": "self_critique",
      "cycle_index": 1,
      "output": "Need to confirm whether thread pool or connection pool was the primary bottleneck.",
      "tokens_used": 150,
      "timing_ms": 1100.0
    },
    {
      "stage": "alternatives",
      "cycle_index": 1,
      "output": "Third-party payment gateway timeout could also cause queue saturation.",
      "tokens_used": 140,
      "timing_ms": 950.0
    },
    {
      "stage": "evidence_assessment",
      "cycle_index": 1,
      "output": "Evidence logs show local DB exhaustion before external gateway retries. Confidence: 0.88.",
      "tokens_used": 190,
      "timing_ms": 870.0
    },
    {
      "stage": "conclusion",
      "cycle_index": 1,
      "output": "Database pool exhaustion in payment processor caused request queuing.",
      "tokens_used": 0,
      "timing_ms": 0.0
    }
  ],
  "conclusion": {
    "summary": "Database pool exhaustion in payment processor caused request queuing.",
    "confidence": 0.88,
    "evidence_refs": [],
    "unresolved_questions": [],
    "metadata": {
      "concluded_in_cycle": 1
    }
  },
  "evidence": [],
  "metadata": {}
}
```

## 2. Python Programmatic Interface

```python
from nova.agent.thought_engine import CancellationToken, ThoughtEngine
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.memory.thought_models import ThoughtCycleConfig
from nova.model.provider import ModelProvider

# Initialization
engine = ThoughtEngine(
    provider=model_provider,
    memory_store=memory_store,
    default_config=ThoughtCycleConfig(
        max_cycles=5,
        max_generated_tokens=4000,
        timeout_seconds=30.0,
    ),
)

# Execution
record = await engine.execute(
    seed_prompt="What caused the system anomaly?",
    cancellation_token=CancellationToken(),
    on_stage_callback=my_stage_listener,
)
```
