# API Contracts — Sprint 09: Dream Generator & Simulation Isolation

## 1. Domain Models & Schemas

### 1.1 Dream Generation & Scenarios (`nova.dreams.generator`)

#### `NoveltySeed`
```python
class NoveltySeed(BaseModel):
    seed_id: str = Field(default_factory=uuid4)
    prompt: str = Field(min_length=1, max_length=1000)
    domain: Optional[str] = None
    divergence_level: float = Field(default=0.7, ge=0.0, le=1.0)
    tags: List[str] = Field(default_factory=list)
```

#### `DreamGenerationConfig`
```python
class DreamGenerationConfig(BaseModel):
    max_tokens: int = Field(default=3000, ge=100, le=3000)
    temperature: float = Field(default=0.85, ge=0.0, le=2.0)
    timeout_seconds: float = Field(default=15.0, ge=0.5, le=120.0)
    max_parent_concepts: int = Field(default=5, ge=1, le=20)
```

#### `DreamScenario`
```python
class DreamScenario(BaseModel):
    dream_id: str = Field(default_factory=uuid4)
    title: str = Field(min_length=1, max_length=256)
    premise: str = Field(min_length=1)
    exploration_goals: List[str] = Field(default_factory=list)
    parent_memory_refs: List[str] = Field(default_factory=list)
    novelty_seed: str = Field(min_length=1)
    is_simulation: bool = Field(default=True)
    status: str = Field(default="SIMULATION")
    tokens_used: int = Field(default=0, ge=0)
    budget_exceeded: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utc_now)
    metadata: Dict[str, Any] = Field(default_factory=dict)
```

---

### 1.2 Bounded Simulator (`nova.dreams.simulator`)

#### `SimulationStep`
```python
class SimulationStep(BaseModel):
    step_index: int = Field(ge=0)
    action: str = Field(min_length=1)
    hypothetical_observation: str = Field(min_length=1)
    state_delta: Dict[str, Any] = Field(default_factory=dict)
    tokens_used: int = Field(default=0, ge=0)
```

#### `HypothesisCandidate`
```python
class HypothesisCandidate(BaseModel):
    hypothesis_id: str = Field(default_factory=uuid4)
    dream_id: str
    statement: str = Field(min_length=1)
    source_type: str = "simulation"
    status: str = "HYPOTHESIS"
    parent_memory_refs: List[str] = Field(default_factory=list)
    confidence: float = Field(default=0.35, ge=0.0, le=1.0)
    requires_verification: bool = True
    created_at: datetime = Field(default_factory=utc_now)
```

#### `SimulationResult`
```python
class SimulationResult(BaseModel):
    dream_id: str
    scenario_title: str
    is_simulation: bool = True
    status: str = "SIMULATION"
    steps: List[SimulationStep] = Field(default_factory=list)
    final_state: Dict[str, Any] = Field(default_factory=dict)
    insights: List[str] = Field(default_factory=list)
    hypotheses: List[HypothesisCandidate] = Field(default_factory=list)
    total_tokens: int = Field(default=0, ge=0)
    execution_time_ms: float = Field(default=0.0, ge=0.0)
    terminated_early: bool = False
    termination_reason: Optional[str] = None
```

---

### 1.3 Simulation Isolation & Guardrails (`nova.memory.isolation`)

#### `SimulationRecord`
```python
class SimulationRecord(BaseModel):
    dream_id: str = Field(default_factory=uuid4)
    title: str = Field(min_length=1, max_length=256)
    content: str = Field(min_length=1)
    parent_memory_refs: List[str] = Field(default_factory=list)
    is_simulation: bool = Field(default=True)
    status: str = Field(default="SIMULATION")
    novelty_seed: Optional[str] = None
    tokens_consumed: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=utc_now)
    metadata: Dict[str, Any] = Field(default_factory=dict)
```

#### `SimulationIsolationValidator`
```python
class SimulationIsolationValidator:
    @classmethod
    def validate_create(cls, item: Union[MemoryItem, MemoryItemCreate, Dict[str, Any]]) -> None: ...

    @classmethod
    def validate_update(cls, existing_item: MemoryItem, update_data: Union[MemoryItemUpdate, Dict[str, Any]]) -> None: ...

    @classmethod
    def filter_factual_memories(cls, memories: Sequence[MemoryItem], include_simulations: bool = False) -> List[MemoryItem]: ...
```
