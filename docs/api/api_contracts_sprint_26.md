# Sprint 26: API Contracts & Interface Specifications

## Metadata
- **Sprint:** Sprint 26 (Autonomous ReAct Multi-Step Tool Planner & Execution DAG)
- **Phase:** Phase 18
- **Module:** `src/nova/agent/` & `src/nova/cli/plan_cmd.py`
- **Status:** COMPLETED & APPROVED

---

## 1. Core Data Models (`src/nova/agent/schemas.py`)

### 1.1 `StepStatus` (Enum)
```python
class StepStatus(str, Enum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ROLLED_BACK = "rolled_back"
```

### 1.2 `ThoughtTrace` (Pydantic Model)
```python
class ThoughtTrace(BaseModel):
    thought: str = Field(..., description="Logical reasoning rationale behind selecting this step.")
    action: str = Field(..., description="Target tool or action name to invoke.")
    action_input: Dict[str, Any] = Field(default_factory=dict, description="Parameters and arguments passed to the tool.")
    expected_output: str = Field(default="", description="Anticipated structure or hypothesis of the output.")
    timestamp: float = Field(default_factory=time.time, description="Unix epoch timestamp when the thought was recorded.")
```

### 1.3 `PlanStep` (Pydantic Model)
```python
class PlanStep(BaseModel):
    step_id: str = Field(..., description="Unique identifier for the step (e.g. 'step_1').")
    title: str = Field(..., description="Short descriptive title of the step.")
    tool_name: str = Field(..., description="Name of registered tool to execute.")
    tool_parameters: Dict[str, Any] = Field(default_factory=dict, description="Arguments passed to the tool.")
    thought_trace: Optional[ThoughtTrace] = Field(default=None, description="ReAct reasoning trace.")
    dependencies: List[str] = Field(default_factory=list, description="List of prerequisite step IDs.")
    status: StepStatus = Field(default=StepStatus.PENDING, description="Execution lifecycle status.")
    output: Optional[Any] = Field(default=None, description="Execution output result returned by the tool.")
    error_message: Optional[str] = Field(default=None, description="Error description if step failed.")
    duration_ms: float = Field(default=0.0, description="Execution duration in milliseconds.")
    is_critical: bool = Field(default=True, description="If True, failure of this step aborts plan.")
```

### 1.4 `PlanDAG` (Pydantic Model)
```python
class PlanDAG(BaseModel):
    plan_id: str
    goal: str
    steps: Dict[str, PlanStep] = Field(default_factory=dict)
    created_at: float = Field(default_factory=time.time)
    metadata: Dict[str, Any] = Field(default_factory=dict)
```

**Key Methods:**
- `add_step(step: PlanStep) -> None`: Inserts node and verifies acyclicity.
- `topological_sort() -> List[List[str]]`: Returns ordered execution layers where each layer's steps execute concurrently.
- `validate_acyclic() -> bool`: Verifies zero circular dependencies using Kahn's algorithm; raises `CyclicPlanError`.
- `render_ascii() -> str`: Formats human-readable ASCII dependency tree.

### 1.5 `ReActPlanResult` (Pydantic Model)
```python
class ReActPlanResult(BaseModel):
    plan_id: str
    goal: str
    status: str  # "completed", "failed", "rolled_back"
    executed_steps: int = 0
    failed_steps: int = 0
    duration_ms: float = 0.0
    final_synthesis: Optional[str] = None
    snapshots_taken: int = 0
    rollback_occurred: bool = False
    audit_log_path: Optional[str] = None
    step_outputs: Dict[str, Any] = Field(default_factory=dict)
```

---

## 2. Service Contracts

### 2.1 `ReActPlanner` (`src/nova/agent/react_planner.py`)
```python
class ReActPlanner:
    def __init__(
        self,
        provider: Optional[ModelProvider] = None,
        tool_registry: Optional[ToolRegistry] = None,
        max_steps: int = 10,
    ) -> None: ...

    async def plan_goal(self, goal: str, context: Optional[str] = None) -> PlanDAG: ...

    async def replan(
        self,
        current_plan: PlanDAG,
        failed_step_id: str,
        actual_output: Any,
        error_message: Optional[str] = None,
    ) -> PlanDAG: ...
```

### 2.2 `LoopCircuitBreaker` (`src/nova/agent/circuit_breaker.py`)
```python
class LoopCircuitBreaker:
    def __init__(
        self,
        max_repeated_calls: int = 3,
        consecutive_failure_threshold: int = 3,
        max_total_steps: int = 20,
    ) -> None: ...

    def record_invocation(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> str: ...
    def record_success(self) -> None: ...
    def record_failure(self, error_message: str) -> None: ...
    def check_dag_cycles(self, plan: PlanDAG) -> None: ...
    def reset(self) -> None: ...
```

### 2.3 `WorkspaceSnapshotManager` (`src/nova/agent/snapshot_manager.py`)
```python
class WorkspaceSnapshotManager:
    def __init__(
        self,
        workspace_root: Optional[Path | str] = None,
        audit_log_path: Optional[Path | str] = None,
        ignored_dirs: Optional[Set[str]] = None,
    ) -> None: ...

    def capture_snapshot(self, snapshot_id: Optional[str] = None, subdirectories: Optional[List[str]] = None) -> str: ...
    def get_diffs(self, snapshot_id: str) -> Dict[str, List[str]]: ...
    def rollback(self, snapshot_id: str) -> Dict[str, Any]: ...
    def log_audit_entry(
        self,
        goal: str,
        plan_id: str,
        status: str,
        diffs: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None: ...
```

### 2.4 `ToolDAGRunner` (`src/nova/agent/dag_runner.py`)
```python
class ToolDAGRunner:
    def __init__(
        self,
        tool_registry: Optional[ToolRegistry] = None,
        circuit_breaker: Optional[LoopCircuitBreaker] = None,
        snapshot_manager: Optional[WorkspaceSnapshotManager] = None,
        planner: Optional[ReActPlanner] = None,
        concurrency_limit: int = 4,
        enable_rollback_on_failure: bool = True,
        max_replans: int = 2,
    ) -> None: ...

    async def execute(
        self,
        plan: PlanDAG,
        interactive_callback: Optional[Callable[[PlanStep], Awaitable[bool]]] = None,
    ) -> ReActPlanResult: ...
```

---

## 3. CLI Interface Contract

```bash
nova plan "<goal>" [OPTIONS]

Options:
  --interactive         Prompt for interactive confirmation before each tool step
  --dry-run             Generate and display the ASCII DAG plan without running tools
  --max-steps INTEGER   Maximum number of steps permitted (default: 10)
  --workspace-dir PATH  Workspace directory root for snapshot tracking (default: '.')
  --provider {auto,ollama,mock}
                        Model provider to use for ReAct reasoning
  --json                Output result in structured JSON format
  -h, --help            Show usage information
```
