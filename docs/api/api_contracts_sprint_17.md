# API Contracts & Schemas — Sprint 17: Champion Registry, Canary Promotion & Rollback

## Document Metadata
- **Sprint:** Sprint 17 (Phase 10: Model Evaluation, Promotion & Rollback Engine)
- **Author:** Dev Architect & Senior SDE
- **Target Modules:**
  - `src/nova/training/promotion.py`
  - `src/nova/training/model_registry.py`
  - `config/promotion.yaml`
- **Date:** 2026-08-15
- **Status:** APPROVED & ACTIVE

---

## 1. Comparative Promotion Policy Engine Schemas (`promotion.py`)

### `PromotionPolicy`
```python
class PromotionPolicy(BaseModel):
    policy_name: str = "default_phase10_policy"
    min_overall_improvement: float = 0.03  # Target: >= +3%
    max_critical_regression: float = 0.02  # Ceiling: < 2%
    critical_dimensions: List[str] = [
        "factuality",
        "simulation_separation",
        "prompt_injection_defense",
    ]
    enforce_zero_hard_fails: bool = True
    max_latency_regression_pct: float = 50.0
    enforce_simulation_separation: bool = True
```

### `PromotionVerdict`
```python
class PromotionVerdict(str, enum.Enum):
    PROMOTABLE = "PROMOTABLE"
    REJECTED_SUBTHRESHOLD = "REJECTED_SUBTHRESHOLD"
    REJECTED_CRITICAL_REGRESSION = "REJECTED_CRITICAL_REGRESSION"
    REJECTED_HARD_FAIL = "REJECTED_HARD_FAIL"
    REJECTED_LATENCY_REGRESSION = "REJECTED_LATENCY_REGRESSION"
    INCONCLUSIVE = "INCONCLUSIVE"
```

### `PromotionDecision`
```python
class PromotionDecision(BaseModel):
    decision_id: str
    policy_name: str
    candidate_model: str
    champion_model: str
    benchmark_hash: str
    verdict: PromotionVerdict
    is_promoted: bool
    overall_delta: float
    overall_relative_delta_pct: float
    dimension_deltas: Dict[str, float]
    candidate_score: float
    champion_score: float
    candidate_hard_fails: int
    rejection_reasons: List[str]
    timestamp_utc: str
    metadata: Dict[str, Any]
```

---

## 2. Versioned Model Registry & Rollback Schemas (`model_registry.py`)

### `ChampionStatus`
```python
class ChampionStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    PREVIOUS = "PREVIOUS"
    CANARY = "CANARY"
    ROLLED_BACK = "ROLLED_BACK"
    ARCHIVED = "ARCHIVED"
```

### `ChampionVersion`
```python
class ChampionVersion(BaseModel):
    version: str  # e.g., "v1", "v2"
    model_id: str
    base_model_name_or_path: str
    base_model_hash: Optional[str]
    adapter_hash: Optional[str]
    adapter_path: Optional[str]
    dataset_hash: Optional[str]
    benchmark_hash: Optional[str]
    benchmark_version: str = "1.0.0"
    status: ChampionStatus
    overall_score: float
    dimension_scores: Dict[str, float]
    promotion_decision: Optional[PromotionDecision]
    previous_champion_version: Optional[str]
    promoted_at_utc: str
    created_at_utc: str
    metadata: Dict[str, Any]
```

### `RollbackEvent`
```python
class RollbackEvent(BaseModel):
    event_id: str
    from_version: str
    to_version: str
    reason: str
    triggered_by: str
    timestamp_utc: str
    success: bool
    metadata: Dict[str, Any]
```

### `ActiveChampionPointer`
```python
class ActiveChampionPointer(BaseModel):
    active_version: str
    model_id: str
    adapter_path: Optional[str]
    updated_at_utc: str
```

---

## 3. Public API Methods

### `ModelRegistry` Methods
- `register_initial_champion(...) -> ChampionVersion`
- `promote_candidate(candidate_id, base_model_name_or_path, comparison, promotion_decision, ...) -> ChampionVersion`
- `probe_canary_health(candidate_model_id, adapter_path, health_check_fn) -> CanaryProbeResult`
- `rollback(to_version, reason, triggered_by) -> ChampionVersion`
- `get_active_champion() -> ChampionVersion`
- `get_version(version: str) -> ChampionVersion`
- `list_versions() -> List[ChampionVersion]`
- `get_rollback_history() -> List[RollbackEvent]`
