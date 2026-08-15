# API Contracts — Sprint 12: Training Dataset Curator, Provenance & Quality Gate

## 1. Domain Entities & Enums

### `EligibleSource`
```python
class EligibleSource(str, Enum):
    VERIFIED_CORRECTION = "VERIFIED_CORRECTION"
    CONVERSATION = "CONVERSATION"
    TOOL_TRACE = "TOOL_TRACE"
    RESEARCH_SUMMARY = "RESEARCH_SUMMARY"
    REASONING_CONCLUSION = "REASONING_CONCLUSION"
    SIMULATION_REFLECTION = "SIMULATION_REFLECTION"
```

### `ProvenanceRecord`
```python
class ProvenanceRecord(BaseModel):
    provenance_id: UUID
    source_type: EligibleSource
    source_id: str
    actor: str = "user"
    created_at: datetime
    lineage_hash: str
    is_simulation: bool = False
    simulation_label: Optional[str] = None
    transformations: List[str] = []
    metadata: Dict[str, Any] = {}
```

### `CandidateSample`
```python
class CandidateSample(BaseModel):
    sample_id: UUID
    input_text: str
    target_text: str
    domain: str = "general"
    source_type: EligibleSource
    is_synthetic: bool = False
    provenance: ProvenanceRecord
    evidence: List[EvidenceReference] = []
    verification_state: VerificationState = VerificationState.UNKNOWN
    confidence: float = 0.5
    created_at: datetime
    metadata: Dict[str, Any] = {}
```

---

## 2. Quality Gate Contracts

### `QualityScoreBreakdown`
```python
class QualityScoreBreakdown(BaseModel):
    length_score: float
    diversity_score: float
    structure_score: float
    epistemic_score: float
    overall_score: float
```

### `GateResult`
```python
class GateResult(BaseModel):
    passed: bool
    sample_id: UUID
    quality_score: float
    breakdown: QualityScoreBreakdown
    rejection_reasons: List[QualityRejectionCode]
    rejection_details: List[str]
    scrubbed_sample: Optional[CandidateSample]
```

---

## 3. Dataset & Manifest Contracts

### `DatasetManifest`
```python
class DatasetManifest(BaseModel):
    manifest_id: UUID
    version: str
    created_at: datetime
    seed: int
    total_samples: int
    split_counts: Dict[str, int]
    synthetic_count: int
    synthetic_ratio: float
    domain_distribution: Dict[str, int]
    sample_hashes: Dict[str, List[str]]
    dataset_checksum: str
    is_protected: Dict[str, bool]
```

### `CuratedDataset`
```python
class CuratedDataset(BaseModel):
    dataset_id: UUID
    train: List[CandidateSample]
    validation: List[CandidateSample]
    test: List[CandidateSample]
    manifest: DatasetManifest

    def get_training_samples(self) -> List[CandidateSample]: ...
    def get_validation_samples(self) -> List[CandidateSample]: ...
    def get_test_samples(self) -> List[CandidateSample]: ...
    def save_manifest(self, filepath: Path | str) -> None: ...
```
