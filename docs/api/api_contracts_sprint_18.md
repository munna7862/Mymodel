# API Contracts & Schemas — Sprint 18: Controlled Self-Improvement Engine

## Document Metadata
- **Sprint:** Sprint 18 (Phase 11: Controlled Self-Improvement)
- **Author:** Dev Architect & Senior SDE
- **Target Modules:**
  - `src/nova/metacognition/diff_logger.py`
  - `src/nova/metacognition/param_tuner.py`
  - `src/nova/metacognition/prompt_optimizer.py`
  - `src/nova/metacognition/code_sandbox.py`
  - `config/self_improvement.yaml`
- **Date:** 2026-08-15
- **Status:** APPROVED & ACTIVE

---

## 1. Proposal Pipeline & Diff Logger Schemas (`diff_logger.py`)

### `RiskTier`
```python
class RiskTier(str, Enum):
    TIER_1_AUTO = "tier_1_auto"
    TIER_2_APPROVAL_REQUIRED = "tier_2_approval_required"
    TIER_3_FORBIDDEN = "tier_3_forbidden"
```

### `ProposalStatus`
```python
class ProposalStatus(str, Enum):
    PROPOSED = "proposed"
    EVALUATING = "evaluating"
    EVALUATED = "evaluated"
    AWAITING_APPROVAL = "awaiting_approval"
    AUTO_APPROVED = "auto_approved"
    APPLIED = "applied"
    REJECTED = "rejected"
    ROLLED_BACK = "rolled_back"
```

### `MetricDelta`
```python
class MetricDelta(BaseModel):
    metric_name: str
    baseline_value: float
    candidate_value: float
    delta: float
    percent_change: float
    is_improvement: bool
    is_critical: bool = False
```

### `ProposalProvenance`
```python
class ProposalProvenance(BaseModel):
    source_trigger: str
    source_id: Optional[str] = None
    engine: str
    author: str = "nova_metacognition"
    created_at: str
    baseline_hash: str
    candidate_hash: str
```

### `ImprovementProposal`
```python
class ImprovementProposal(BaseModel):
    proposal_id: str
    title: str
    target_type: TargetType
    target_path: str
    risk_tier: RiskTier
    status: ProposalStatus = ProposalStatus.PROPOSED
    baseline_content: str
    candidate_content: str
    diff_unified: str
    metrics: Dict[str, MetricDelta] = Field(default_factory=dict)
    provenance: ProposalProvenance
    rejection_reasons: List[str] = Field(default_factory=list)
    approval_token: Optional[str] = None
    approved_by: Optional[str] = None
    applied_at: Optional[str] = None
    backup_path: Optional[str] = None
```

---

## 2. Parameter Tuner Schemas & Methods (`param_tuner.py`)

### `RetrievalWeights`
```python
class RetrievalWeights(BaseModel):
    vector_weight: float = 0.50
    bm25_weight: float = 0.30
    recency_weight: float = 0.10
    exact_match_weight: float = 0.10
```

### `ParamTuner` Methods
- `evaluate_weights(weights: RetrievalWeights, dataset: RetrievalBenchmarkDataset, top_k: int = 3) -> Dict[str, float]`
- `generate_candidate_grid(baseline: RetrievalWeights, delta: float = 0.10) -> List[RetrievalWeights]`
- `optimize_retrieval_weights(baseline_weights: RetrievalWeights, dataset: RetrievalBenchmarkDataset, trigger_source: str = ...) -> ImprovementProposal`

---

## 3. Prompt Optimizer Schemas & Methods (`prompt_optimizer.py`)

### `PromptBenchmarkSample`
```python
class PromptBenchmarkSample(BaseModel):
    input_vars: Dict[str, str]
    expected_keywords: List[str] = Field(default_factory=list)
    forbidden_keywords: List[str] = Field(default_factory=list)
    reference_output: str = ""
```

### `PromptOptimizer` Methods
- `classify_risk_tier(target_path: str, category: PromptCategory) -> RiskTier`
- `validate_prompt_candidate(candidate_template: str, required_vars: List[str]) -> Tuple[bool, List[str]]`
- `evaluate_prompt(template: str, test_samples: List[PromptBenchmarkSample], model_runner: Optional[Callable]) -> Dict[str, float]`
- `generate_variants(base_template: str, strategy: PromptMutationStrategy) -> List[str]`
- `optimize_prompt(base_template: str, required_vars: List[str], test_samples: List[PromptBenchmarkSample], target_path: str, category: PromptCategory, ...) -> ImprovementProposal`

---

## 4. Code Candidate Isolation & Sandbox Schemas (`code_sandbox.py`)

### `SandboxExecutionResult`
```python
class SandboxExecutionResult(BaseModel):
    success: bool
    return_value: Optional[Any] = None
    stdout: str = ""
    stderr: str = ""
    execution_time_ms: float = 0.0
    error_message: Optional[str] = None
    ast_violations: List[str] = Field(default_factory=list)
```

### `IsolatedCodeSandbox` & `CodeCandidateEvaluator` Methods
- `CodeASTValidator.validate_code(source_code: str) -> Tuple[bool, List[str]]`
- `IsolatedCodeSandbox.execute_code_snippet(candidate_code: str, test_harness_code: str = "") -> SandboxExecutionResult`
- `CodeCandidateEvaluator.evaluate_candidate(baseline_code: str, candidate_code: str, test_assertions: str, target_path: str, ...) -> ImprovementProposal`
