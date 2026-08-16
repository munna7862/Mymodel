# Sprint 22: API Contracts & Domain Schemas

## Document Metadata
- **Sprint:** Sprint 22 (Web Q&A Dataset Synthesis, 4-bit QLoRA Web Fine-Tuning & Universal Verification)
- **Phase:** Phase 14 (Internet & Web Ingestion Training Pipeline)
- **Author:** Dev Architect & Senior SDE
- **Status:** APPROVED & ACTIVE

---

## 1. Domain Schemas & Contracts

### 1.1 Instruction-Tuning Q&A Synthesizer (`nova.training.synthesis`)

```python
class SynthesisPerspective(str, Enum):
    CONCEPTUAL = "conceptual"
    PROCEDURAL_CODE = "procedural_code"
    COMPARATIVE_ANALYTICAL = "comparative_analytical"
    EDGE_CASE = "edge_case"

class SynthesisConfig(BaseModel):
    model_name: str = "cognitivecomputations/Dolphin3.0-Qwen2.5-3b"
    perspectives: List[SynthesisPerspective]
    min_chunk_tokens: int = 20
    max_chunk_tokens: int = 2048
    min_answer_words: int = 5
    min_factual_score: float = 0.35
    temperature: float = 0.3
    chat_template: str = "chatml"
    system_prompt: str

class QAPair(BaseModel):
    pair_id: str
    chunk_id: str
    source_url: str
    perspective: SynthesisPerspective
    question: str
    answer: str
    chatml_text: str
    factual_score: float
    is_aligned: bool
    token_count: int
    pair_hash: str
    metadata: Dict[str, Any]
```

### 1.2 Web Dataset Curator & Mixture Governor (`nova.training.web_curator`)

```python
class WebSampleSource(str, Enum):
    WEB_SYNTHETIC = "web_synthetic"
    ORGANIC_MEMORY = "organic_memory"

class CuratedWebSample(BaseModel):
    sample_id: str
    prompt: str
    completion: str
    chatml_text: str
    source_type: WebSampleSource
    domain: str = "general"
    entropy_score: float
    token_count: int
    content_hash: str
    metadata: Dict[str, Any]

class WebCuratorConfig(BaseModel):
    min_tokens: int = 8
    max_tokens: int = 2048
    min_entropy: float = 2.2
    dedup_similarity_threshold: float = 0.85
    max_web_ratio: float = 0.40
    train_ratio: float = 0.80
    val_ratio: float = 0.10
    test_ratio: float = 0.10
    seed: int = 42
    version: str = "1.0.0"

class WebDatasetManifest(BaseModel):
    manifest_id: str
    version: str
    created_at: str
    seed: int
    total_samples: int
    split_counts: Dict[str, int]
    web_synthetic_count: int
    organic_memory_count: int
    web_ratio: float
    domain_distribution: Dict[str, int]
    split_hashes: Dict[str, List[str]]
    dataset_checksum: str
    is_protected: Dict[str, bool]

class CuratedWebDataset(BaseModel):
    dataset_id: str
    train: List[CuratedWebSample]
    validation: List[CuratedWebSample]
    test: List[CuratedWebSample]
    manifest: WebDatasetManifest
```

### 1.3 Web QLoRA Training Pipeline (`nova.training.web_trainer`)

```python
class WebTrainingConfig(BaseModel):
    base_model: str = "cognitivecomputations/Dolphin3.0-Qwen2.5-3b"
    max_steps: int = 25
    learning_rate: float = 2e-4
    micro_batch_size: int = 1
    gradient_accumulation_steps: int = 8
    max_seq_length: int = 1024
    max_vram_gb: float = 4.0
    min_benchmark_score: float = 0.70
    output_dir: str = "models/candidates"
    device: str = "auto"

class WebTrainingReport(BaseModel):
    candidate_id: str
    status: str
    total_steps: int
    initial_loss: float
    final_loss: float
    loss_reduction_pct: float
    peak_vram_mb: float
    benchmark_score: float
    benchmark_passed: bool
    adapter_path: str
    manifest_checksum: str
    duration_seconds: float
    error_message: Optional[str] = None
```

### 1.4 Universal Exporter (`nova.training.exporter`)

```python
class ExportManifest(BaseModel):
    model_name: str
    base_model: str
    export_format: str
    created_at: str
    export_path: str
    files: List[str]
    metadata: Dict[str, Any]
```

---

## 2. CLI Interface Contracts

### 2.1 `nova web train`
- **Command:** `nova web train [--source <url_or_topic>] [--arxiv] [--max-steps 25] [--db-path ...] [--json]`
- **Description:** Runs full autonomous training loop: ingests web content, synthesizes ChatML Q&A pairs, curates balanced dataset mixture, trains 4-bit QLoRA adapter within RTX 3050 hardware guardrails (< 4.0 GB VRAM), evaluates benchmark performance, and exports Ollama Modelfile + Hugging Face package.
- **Output:** Human-readable training & evaluation summary table or structured JSON payload.

### 2.2 `nova web list`
- **Command:** `nova web list [--limit 20] [--db-path ...] [--json]`
- **Description:** Displays indexed web documents, statuses, token/character metrics, and target URLs.
