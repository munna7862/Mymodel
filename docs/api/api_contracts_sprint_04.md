# Sprint 04: API Contracts & Domain Schemas — Vector Index, Hybrid Retrieval & Memory Consolidation

## 1. Vector Store & CPU Embeddings Contracts

### `CPUEmbeddingPipeline`
CPU-only embedding generator ensuring zero GPU allocation or Dolphin inference contention.

```python
class CPUEmbeddingPipeline:
    def __init__(self, dimension: int = 384, model_name: str = "all-MiniLM-L6-v2") -> None: ...
    def embed_text(self, text: str) -> List[float]: ...
    def embed_batch(self, texts: Sequence[str]) -> List[List[float]]: ...
```

### `VectorStore`
Rebuildable local vector index with cosine similarity search and persistence.

```python
class VectorStore:
    def __init__(self, index_path: Optional[Union[str, Path]] = None, embedding_pipeline: Optional[CPUEmbeddingPipeline] = None) -> None: ...
    def add(self, memory_id: str, content: str, metadata: Optional[Dict[str, Any]] = None) -> None: ...
    def add_batch(self, items: Sequence[Tuple[str, str, Optional[Dict[str, Any]]]]) -> None: ...
    def get(self, memory_id: str) -> Optional[VectorEntry]: ...
    def delete(self, memory_id: str) -> bool: ...
    def clear(self) -> None: ...
    def count(self) -> int: ...
    def search(self, query: str, top_k: int = 10, min_similarity: float = 0.0, filter_fn: Optional[Callable[[Dict[str, Any]], bool]] = None) -> List[VectorSearchResult]: ...
    def save(self, path: Optional[Union[str, Path]] = None) -> None: ...
    def load(self, path: Optional[Union[str, Path]] = None) -> None: ...
```

---

## 2. Hybrid Retrieval Contracts

### `HybridRetrievalWeights`
Configurable multi-factor weighting schema.

```python
class HybridRetrievalWeights(BaseModel):
    semantic: float = 0.40      # Semantic vector similarity weight
    importance: float = 0.20    # Intrinsic importance weight
    recency: float = 0.15       # Recency decay weight
    relevance: float = 0.15     # Lexical / domain relevance weight
    confidence: float = 0.10    # Confidence level weight
```

### `ScoredMemoryItem`
Retrieved memory item enriched with composite and component scores.

```python
class ScoredMemoryItem(BaseModel):
    memory: MemoryItem
    hybrid_score: float
    semantic_similarity: float
    importance_score: float
    recency_score: float
    relevance_score: float
    confidence_score: float
    score_breakdown: Dict[str, float]
```

### `HybridRetrievalEngine`
Unified hybrid search orchestrator.

```python
class HybridRetrievalEngine:
    async def retrieve(
        self,
        query: str,
        top_k: int = 10,
        weights: Optional[HybridRetrievalWeights] = None,
        include_simulation: bool = False,
        type_filter: Optional[str] = None,
        status_filter: Optional[MemoryStatus] = MemoryStatus.ACTIVE,
        min_score: float = 0.0,
        recency_half_life_days: float = 7.0,
    ) -> List[ScoredMemoryItem]: ...
```

---

## 3. Context Budgeting & Consolidation Contracts

### `ContextBudgetManager`
Token budget packer and deduplicator.

```python
class ContextBudgetManager:
    def estimate_tokens(self, text: str) -> int: ...
    def deduplicate(self, items: Sequence[ScoredMemoryItem], similarity_threshold: float = 0.80) -> Tuple[List[ScoredMemoryItem], int]: ...
    def fit_budget(self, items: Sequence[ScoredMemoryItem], max_tokens: int, deduplicate_first: bool = True, similarity_threshold: float = 0.80) -> BudgetFitResult: ...
```

### `MemoryConsolidator`
Non-destructive memory synthesizer.

```python
class MemoryConsolidator:
    async def consolidate_memories(
        self,
        sqlite_store: SQLiteMemoryStore,
        memory_ids: Sequence[str],
        summary_content: Optional[str] = None,
        summary_type: str = "semantic",
        vector_store: Optional[VectorStore] = None,
    ) -> MemoryItem: ...
```
