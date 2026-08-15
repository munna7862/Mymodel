# API Contracts & Schemas — Sprint 15: Closed-Loop Idle Autonomous Training & User Interruption

## Document Metadata
- **Sprint:** Sprint 15 (Phase 9: Autonomous Idle Training)
- **Author:** Dev Architect & Senior SDE
- **Target Modules:** `src/nova/scheduler/training_scheduler.py`, `src/nova/scheduler/interrupt_handler.py`, `config/scheduler.yaml`
- **Date:** 2026-08-15
- **Status:** APPROVED & SIGNED OFF

---

## 1. Domain Entities & Schemas

### 1.1 `TrainingSchedulerState` (Enum)
Defines the lifecycle state machine for background training runs:

```python
class TrainingSchedulerState(str, Enum):
    IDLE_EVALUATION = "IDLE_EVALUATION"  # Polling/evaluating governor readiness
    CURATING = "CURATING"                # Extracting raw candidate samples
    VALIDATING = "VALIDATING"            # Filtering via QualityGate
    TRAINING = "TRAINING"                # Actively stepping QLoRATrainer
    CHECKPOINTING = "CHECKPOINTING"      # Writing weights and state to disk
    PAUSED = "PAUSED"                    # Stopped at safe boundary due to interruption
    COMPLETED = "COMPLETED"              # Successfully finished run and registered candidate
    ABORTED = "ABORTED"                  # Aborted due to low sample count or gate rejection
    FAILED = "FAILED"                    # Terminated with unhandled exception
```

---

### 1.2 `InterruptionReason` (Enum)
Categorical reasons for interrupting or pausing background training:

```python
class InterruptionReason(str, Enum):
    USER_ACTIVITY = "USER_ACTIVITY"          # Keyboard/mouse input detected
    CHAT_REQUEST = "CHAT_REQUEST"            # Incoming interactive user message
    THERMAL_THROTTLE = "THERMAL_THROTTLE"    # GPU temp crossed soft limit (78°C)
    BATTERY_LOW = "BATTERY_LOW"              # Battery dropped below pause floor (45%)
    AC_DISCONNECTED = "AC_DISCONNECTED"      # AC power disconnected
    RAM_INSUFFICIENT = "RAM_INSUFFICIENT"    # System RAM dropped below 3.5 GB
    MANUAL_STOP = "MANUAL_STOP"              # Explicit cancellation request
    SHUTDOWN = "SHUTDOWN"                    # System or service shutdown
```

---

### 1.3 `InterruptionEvent` (Pydantic Schema)
Audit record capturing interruption timing and latency metrics:

```python
class InterruptionEvent(BaseModel):
    reason: str
    requested_at_monotonic: float
    requested_at_utc: str
    acknowledged_at_monotonic: Optional[float] = None
    step_at_interrupt: Optional[int] = None
    checkpoint_path: Optional[str] = None
    resources_reclaimed: bool = False
    reclaimed_at_monotonic: Optional[float] = None
    inference_restored_at_monotonic: Optional[float] = None
    total_latency_ms: Optional[float] = None
    within_budget: Optional[bool] = None
    details: Dict[str, Any] = Field(default_factory=dict)
```

---

### 1.4 `TrainingCycleResult` (Pydantic Schema)
Standardized result contract for an autonomous training cycle:

```python
class TrainingCycleResult(BaseModel):
    cycle_id: str
    state: TrainingSchedulerState
    started_at_utc: str
    completed_at_utc: Optional[str] = None
    candidate_id: Optional[str] = None
    samples_curated: int = 0
    samples_passed_gate: int = 0
    steps_completed: int = 0
    checkpoint_path: Optional[str] = None
    registered_metadata: Optional[Dict[str, Any]] = None
    interruption: Optional[Dict[str, Any]] = None
    reasons: List[str] = Field(default_factory=list)
    error_message: Optional[str] = None
```

---

## 2. Service Interface Contracts

### 2.1 `TrainingInterruptHandler`
```python
class TrainingInterruptHandler:
    def __init__(self, latency_budget_ms: float = 2500.0, cuda_reclaim_hook: Optional[Callable[[], None]] = None) -> None: ...
    @property
    def is_interrupted(self) -> bool: ...
    @property
    def is_inference_ready(self) -> bool: ...
    def request_interrupt(self, reason: Union[InterruptionReason, str] = InterruptionReason.USER_ACTIVITY, details: Optional[Dict[str, Any]] = None) -> InterruptionEvent: ...
    def notify_step_boundary(self, step: int, checkpoint_path: Optional[Union[str, Path]] = None) -> None: ...
    def reclaim_resources(self) -> None: ...
    def reset(self) -> None: ...
    def get_latest_interruption(self) -> Optional[InterruptionEvent]: ...
    def get_history(self) -> List[InterruptionEvent]: ...
```

### 2.2 `TrainingScheduler`
```python
class TrainingScheduler:
    def __init__(
        self,
        config: Optional[TrainingSchedulerConfig] = None,
        governor: Optional[ResourceGovernor] = None,
        collector: Optional[CandidateCollector] = None,
        curator: Optional[DatasetCurator] = None,
        quality_gate: Optional[QualityGate] = None,
        registry: Optional[CandidateAdapterRegistry] = None,
        interrupt_handler: Optional[TrainingInterruptHandler] = None,
    ) -> None: ...
    
    @classmethod
    def from_config_file(cls, config_path: Union[str, Path]) -> TrainingScheduler: ...
    
    @property
    def state(self) -> TrainingSchedulerState: ...
    
    def run_cycle(self, candidate_samples_override: Optional[List[CandidateSample]] = None) -> TrainingCycleResult: ...
    def resume_training(self, candidate_id: str, dataset_samples: List[Dict[str, Any]]) -> TrainingCycleResult: ...
    def interrupt_training(self, reason: Union[InterruptionReason, str] = InterruptionReason.USER_ACTIVITY) -> InterruptionEvent: ...
    def recover_from_crash(self) -> Dict[str, Any]: ...
```

---

## 3. Immutability & Safety Guarantees

1. **Champion Firewall:** The scheduler treats `models/champion` strictly as a read-only directory. All candidate checkpoints and metadata write strictly to `models/candidates/<candidate_id>`.
2. **Phase 10 Non-Promotion:** Upon successful completion, the candidate adapter is registered under status `REGISTERED`. Automatic promotion is strictly forbidden.
3. **Safe Boundary Latency:** When user activity occurs, the cancellation event is evaluated at the current step boundary, persisting weights to disk before triggering CUDA memory purge and restoring inference readiness.
