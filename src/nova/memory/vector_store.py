"""CPU-based rebuildable vector index and embedding engine for semantic retrieval."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

logger = logging.getLogger("nova.memory.vector_store")


class CPUEmbeddingPipeline:
    """CPU-only embedding pipeline ensuring zero GPU/VRAM allocation or contention."""

    def __init__(self, dimension: int = 384, model_name: str = "all-MiniLM-L6-v2") -> None:
        """Initialize CPU embedding engine.

        Args:
            dimension: Vector embedding dimension (default 384 matching MiniLM-L6-v2).
            model_name: Identifier for embedding model or fallback engine.
        """
        self.dimension = dimension
        self.model_name = model_name
        self._model: Any = None
        self._backend: str = "lightweight_cpu"

        # Attempt to load FastEmbed or sentence-transformers on CPU if installed
        try:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=model_name)
            self._backend = "fastembed_cpu"
            logger.info("Initialized FastEmbed CPU backend with model %s", model_name)
        except Exception:
            try:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(model_name, device="cpu")
                self._backend = "sentence_transformers_cpu"
                logger.info("Initialized sentence-transformers CPU backend with model %s", model_name)
            except Exception:
                self._backend = "lightweight_cpu"
                logger.info("Initialized lightweight deterministic CPU vectorizer (%d-dim)", dimension)

    @property
    def backend(self) -> str:
        """Return active CPU embedding backend name."""
        return self._backend

    def embed_text(self, text: str) -> List[float]:
        """Generate a normalized dense vector embedding for single text."""
        return self.embed_batch([text])[0]

    def embed_batch(self, texts: Sequence[str]) -> List[List[float]]:
        """Generate normalized dense vector embeddings for a batch of texts on CPU."""
        if not texts:
            return []

        if self._backend == "fastembed_cpu" and self._model is not None:
            try:
                embeddings = list(self._model.embed(texts))
                return [self._normalize([float(x) for x in emb]) for emb in embeddings]
            except Exception as e:
                logger.warning("FastEmbed execution error, falling back to lightweight CPU: %s", e)

        elif self._backend == "sentence_transformers_cpu" and self._model is not None:
            try:
                embeddings = self._model.encode(list(texts), convert_to_numpy=True, show_progress_bar=False)
                return [self._normalize([float(x) for x in emb]) for emb in embeddings]
            except Exception as e:
                logger.warning("SentenceTransformers execution error, falling back to lightweight CPU: %s", e)

        # Built-in deterministic lightweight CPU embedding engine
        return [self._lightweight_embed(t) for t in texts]

    def _lightweight_embed(self, text: str) -> List[float]:
        """Generate a deterministic, semantic-preserving subword/n-gram CPU vector."""
        cleaned = text.strip().lower()
        if not cleaned:
            return [0.0] * self.dimension

        vec = [0.0] * self.dimension

        # Token and n-gram extraction
        words = [w for w in cleaned.replace("\n", " ").split(" ") if w]

        # 1. Word-level hashing with TF weighting
        for idx, word in enumerate(words):
            # Positional weight decays slightly for long text
            pos_weight = 1.0 / (1.0 + 0.05 * math.log(idx + 1))
            # Primary word hash
            h1 = int(hashlib.md5(word.encode("utf-8")).hexdigest(), 16)
            dim_idx = h1 % self.dimension
            sign = 1.0 if ((h1 >> 8) & 1) == 0 else -1.0
            vec[dim_idx] += sign * 1.5 * pos_weight

            # Secondary word projection
            h2 = int(hashlib.sha1(word.encode("utf-8")).hexdigest(), 16)
            dim_idx2 = h2 % self.dimension
            sign2 = 1.0 if ((h2 >> 8) & 1) == 0 else -1.0
            vec[dim_idx2] += sign2 * 0.8 * pos_weight

            # 2. Subword / Character 3-grams
            if len(word) >= 3:
                for i in range(len(word) - 2):
                    trigram = word[i : i + 3]
                    ht = int(hashlib.md5(trigram.encode("utf-8")).hexdigest(), 16)
                    tdim = ht % self.dimension
                    tsign = 1.0 if ((ht >> 6) & 1) == 0 else -1.0
                    vec[tdim] += tsign * 0.4 * pos_weight

        # 3. Bigram context hashing
        for i in range(len(words) - 1):
            bigram = f"{words[i]}_{words[i+1]}"
            hb = int(hashlib.sha256(bigram.encode("utf-8")).hexdigest(), 16)
            bdim = hb % self.dimension
            bsign = 1.0 if ((hb >> 4) & 1) == 0 else -1.0
            vec[bdim] += bsign * 1.0

        return self._normalize(vec)

    @staticmethod
    def _normalize(vec: List[float]) -> List[float]:
        """Apply L2 unit normalization to vector."""
        norm_sq = sum(x * x for x in vec)
        if norm_sq <= 1e-12:
            return [0.0] * len(vec)
        norm = math.sqrt(norm_sq)
        return [x / norm for x in vec]


@dataclass
class VectorEntry:
    """Indexed vector representation of a memory item."""

    memory_id: str
    content: str
    vector: List[float]
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class VectorSearchResult:
    """Ranked vector similarity search result."""

    memory_id: str
    similarity: float
    content: str
    metadata: Dict[str, Any] = field(default_factory=dict)


class VectorStore:
    """In-memory and disk-persistable rebuildable vector index using CPU embeddings."""

    def __init__(
        self,
        index_path: Optional[Union[str, Path]] = None,
        embedding_pipeline: Optional[CPUEmbeddingPipeline] = None,
    ) -> None:
        """Initialize Vector Store.

        Args:
            index_path: Optional file path for index persistence (JSON format).
            embedding_pipeline: Optional custom CPUEmbeddingPipeline instance.
        """
        self.index_path = Path(index_path).resolve() if index_path else None
        self.embedding_pipeline = embedding_pipeline or CPUEmbeddingPipeline()
        self._entries: Dict[str, VectorEntry] = {}

        if self.index_path and self.index_path.exists():
            self.load()

    def add(
        self,
        memory_id: str,
        content: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Embed and index a single memory record."""
        vector = self.embedding_pipeline.embed_text(content)
        entry = VectorEntry(
            memory_id=memory_id,
            content=content,
            vector=vector,
            metadata=metadata or {},
        )
        self._entries[memory_id] = entry

    def add_batch(
        self,
        items: Sequence[Tuple[str, str, Optional[Dict[str, Any]]]],
    ) -> None:
        """Embed and index a batch of (memory_id, content, metadata) tuples."""
        if not items:
            return

        texts = [it[1] for it in items]
        vectors = self.embedding_pipeline.embed_batch(texts)

        for (mem_id, content, meta), vec in zip(items, vectors):
            self._entries[mem_id] = VectorEntry(
                memory_id=mem_id,
                content=content,
                vector=vec,
                metadata=meta or {},
            )

    def get(self, memory_id: str) -> Optional[VectorEntry]:
        """Retrieve indexed entry by memory ID."""
        return self._entries.get(memory_id)

    def delete(self, memory_id: str) -> bool:
        """Remove a memory record vector from the index."""
        if memory_id in self._entries:
            del self._entries[memory_id]
            return True
        return False

    def clear(self) -> None:
        """Wipe all indexed vectors from memory."""
        self._entries.clear()

    def count(self) -> int:
        """Return total number of indexed vectors."""
        return len(self._entries)

    def search(
        self,
        query: str,
        top_k: int = 10,
        min_similarity: float = 0.0,
        filter_fn: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ) -> List[VectorSearchResult]:
        """Perform cosine similarity search against indexed memory vectors.

        Args:
            query: Query text string.
            top_k: Maximum ranked results to return.
            min_similarity: Minimum similarity score threshold (0.0 to 1.0).
            filter_fn: Optional boolean predicate filtering candidate metadata.

        Returns:
            List of VectorSearchResult ordered by descending similarity score.
        """
        if not self._entries or not query.strip():
            return []

        query_vec = self.embedding_pipeline.embed_text(query)
        results: List[VectorSearchResult] = []

        for entry in self._entries.values():
            if filter_fn is not None and not filter_fn(entry.metadata):
                continue

            sim = self._cosine_similarity(query_vec, entry.vector)
            if sim >= min_similarity:
                results.append(
                    VectorSearchResult(
                        memory_id=entry.memory_id,
                        similarity=round(sim, 6),
                        content=entry.content,
                        metadata=entry.metadata.copy(),
                    )
                )

        results.sort(key=lambda r: r.similarity, reverse=True)
        return results[:top_k]

    @staticmethod
    def _cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
        """Calculate cosine similarity bounded in [0.0, 1.0] for unit vectors."""
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0

        dot = sum(a * b for a, b in zip(vec_a, vec_b))
        # Map cosine range [-1.0, 1.0] to normalized [0.0, 1.0]
        bounded = max(-1.0, min(1.0, dot))
        return (bounded + 1.0) / 2.0

    def save(self, path: Optional[Union[str, Path]] = None) -> None:
        """Persist vector index to disk in JSON format."""
        save_path = Path(path).resolve() if path else self.index_path
        if not save_path:
            raise ValueError("No target path specified for VectorStore.save()")

        save_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "dimension": self.embedding_pipeline.dimension,
            "backend": self.embedding_pipeline.backend,
            "count": len(self._entries),
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "entries": [asdict(entry) for entry in self._entries.values()],
        }

        with open(save_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

        logger.info("Saved %d vectors to %s", len(self._entries), save_path)

    def load(self, path: Optional[Union[str, Path]] = None) -> None:
        """Load vector index from disk JSON file."""
        load_path = Path(path).resolve() if path else self.index_path
        if not load_path or not load_path.exists():
            raise FileNotFoundError(f"Vector index file not found: {load_path}")

        with open(load_path, "r", encoding="utf-8") as f:
            payload = json.load(f)

        self._entries.clear()
        for item in payload.get("entries", []):
            entry = VectorEntry(
                memory_id=item["memory_id"],
                content=item["content"],
                vector=item["vector"],
                metadata=item.get("metadata", {}),
                created_at=item.get("created_at", datetime.now(timezone.utc).isoformat()),
            )
            self._entries[entry.memory_id] = entry

        logger.info("Loaded %d vectors from %s", len(self._entries), load_path)


async def rebuild_vector_index(sqlite_store: Any, vector_store: VectorStore) -> int:
    """Completely wipe and rebuild the vector index strictly from authoritative SQLite memory records.

    Args:
        sqlite_store: Active SQLiteMemoryStore instance.
        vector_store: Target VectorStore instance.

    Returns:
        Total count of re-embedded and indexed active memories.
    """
    logger.info("Starting complete vector index rebuild from SQLite...")
    vector_store.clear()

    active_memories = await sqlite_store.get_active_memories_for_rebuild()
    if not active_memories:
        logger.info("No active memories found to rebuild.")
        return 0

    batch_items = [
        (
            m.id,
            m.content,
            {
                "type": m.type,
                "importance": m.importance,
                "confidence": m.confidence,
                "created_at": m.created_at.isoformat(),
                "is_simulation": m.is_simulation,
                "source_type": m.source_type,
            },
        )
        for m in active_memories
    ]

    vector_store.add_batch(batch_items)

    if vector_store.index_path:
        vector_store.save()

    logger.info("Rebuilt vector index successfully with %d active memories.", len(batch_items))
    return len(batch_items)


# Alias for type and architectural naming consistency
CPUVectorStore = VectorStore

