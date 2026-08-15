"""Hybrid retrieval engine combining CPU semantic search and multi-factor metadata scoring."""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nova.memory.models import MemoryItem, MemoryStatus
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.memory.vector_store import VectorSearchResult, VectorStore

logger = logging.getLogger("nova.memory.retrieval")


class HybridRetrievalWeights(BaseModel):
    """Configurable scoring weights for hybrid memory retrieval."""

    semantic: float = Field(default=0.40, ge=0.0, le=1.0, description="Weight for semantic vector similarity.")
    importance: float = Field(default=0.20, ge=0.0, le=1.0, description="Weight for intrinsic importance score.")
    recency: float = Field(default=0.15, ge=0.0, le=1.0, description="Weight for recency time decay score.")
    relevance: float = Field(default=0.15, ge=0.0, le=1.0, description="Weight for lexical/domain relevance affinity.")
    confidence: float = Field(default=0.10, ge=0.0, le=1.0, description="Weight for confidence level.")

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_weights_non_empty(self) -> "HybridRetrievalWeights":
        """Ensure at least one weight is non-zero."""
        total = self.semantic + self.importance + self.recency + self.relevance + self.confidence
        if total <= 0.0:
            raise ValueError("Sum of hybrid retrieval weights must be greater than 0.0.")
        return self

    @property
    def total_weight(self) -> float:
        """Return the sum of all configured factor weights."""
        return self.semantic + self.importance + self.recency + self.relevance + self.confidence


class ScoredMemoryItem(BaseModel):
    """Memory item annotated with composite hybrid score and granular factor breakdown."""

    memory: MemoryItem = Field(..., description="Authoritative SQLite memory record.")
    hybrid_score: float = Field(..., ge=0.0, le=1.0, description="Normalized composite hybrid retrieval score.")
    semantic_similarity: float = Field(default=0.0, ge=0.0, le=1.0, description="Raw cosine similarity score.")
    importance_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Memory importance factor.")
    recency_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Recency decay factor.")
    relevance_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Lexical/domain relevance factor.")
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Confidence factor.")
    score_breakdown: Dict[str, float] = Field(default_factory=dict, description="Detailed component weights and scores.")

    model_config = ConfigDict(from_attributes=True)


class HybridRetrievalEngine:
    """Engine executing hybrid retrieval over SQLite authoritative records and CPU vector index."""

    def __init__(
        self,
        sqlite_store: SQLiteMemoryStore,
        vector_store: VectorStore,
        default_weights: Optional[HybridRetrievalWeights] = None,
    ) -> None:
        """Initialize Hybrid Retrieval Engine.

        Args:
            sqlite_store: Authoritative SQLite storage provider.
            vector_store: CPU vector index provider.
            default_weights: Configurable default retrieval weights.
        """
        self.sqlite_store = sqlite_store
        self.vector_store = vector_store
        self.default_weights = default_weights or HybridRetrievalWeights()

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
    ) -> List[ScoredMemoryItem]:
        """Execute hybrid search combining semantic similarity and multi-factor ranking.

        Args:
            query: User or agent prompt string.
            top_k: Maximum candidate memories to return.
            weights: Optional custom score weights overriding defaults.
            include_simulation: If False (default), filters out simulation records.
            type_filter: Optional memory category filter.
            status_filter: Target status (defaults to ACTIVE).
            min_score: Minimum hybrid threshold filter.
            recency_half_life_days: Half-life parameter for recency decay.

        Returns:
            List of ScoredMemoryItem sorted descending by hybrid_score.
        """
        if not query.strip():
            return []

        active_weights = weights or self.default_weights
        now = datetime.now(timezone.utc)

        # 1. Retrieve candidate vector search results
        vector_results = self.vector_store.search(
            query=query,
            top_k=max(top_k * 3, 50),
            min_similarity=0.0,
            filter_fn=lambda meta: (
                (include_simulation or not meta.get("is_simulation", False))
                and (type_filter is None or meta.get("type") == type_filter)
            ),
        )

        candidate_sim_map: Dict[str, float] = {r.memory_id: r.similarity for r in vector_results}
        candidate_ids = list(candidate_sim_map.keys())

        # If vector index returned few results, pull additional recent candidates from SQLite
        if len(candidate_ids) < top_k:
            db_candidates = await self.sqlite_store.query(
                status=status_filter,
                type=type_filter,
                is_simulation=None if include_simulation else False,
                limit=top_k * 2,
            )
            for m in db_candidates:
                if m.id not in candidate_sim_map:
                    candidate_sim_map[m.id] = 0.0
                    candidate_ids.append(m.id)

        if not candidate_ids:
            return []

        # 2. Fetch authoritative records from SQLite
        memories = await self.sqlite_store.get_many(candidate_ids)
        query_tokens = self._tokenize(query)

        scored_items: List[ScoredMemoryItem] = []
        total_w = active_weights.total_weight

        for mem in memories:
            # Enforce simulation filtering
            if not include_simulation and mem.is_simulation:
                continue

            # Enforce status filtering
            if status_filter and mem.status != status_filter:
                continue

            # Enforce type filtering
            if type_filter and mem.type != type_filter:
                continue

            # Factor 1: Semantic Similarity
            sim = candidate_sim_map.get(mem.id, 0.0)

            # Factor 2: Importance
            imp = mem.importance

            # Factor 3: Recency Decay
            rec = self.compute_recency_score(
                created_at=mem.created_at,
                half_life_days=recency_half_life_days,
                reference_time=now,
            )

            # Factor 4: Lexical / Relevance Affinity
            rel = self.compute_relevance_score(
                query_tokens=query_tokens,
                content=mem.content,
                memory_type=mem.type,
                target_type=type_filter,
            )

            # Factor 5: Confidence
            conf = mem.confidence

            # Composite weighted calculation
            composite_numerator = (
                active_weights.semantic * sim
                + active_weights.importance * imp
                + active_weights.recency * rec
                + active_weights.relevance * rel
                + active_weights.confidence * conf
            )
            composite_score = round(composite_numerator / total_w, 6)

            if composite_score >= min_score:
                scored_items.append(
                    ScoredMemoryItem(
                        memory=mem,
                        hybrid_score=composite_score,
                        semantic_similarity=round(sim, 6),
                        importance_score=round(imp, 6),
                        recency_score=round(rec, 6),
                        relevance_score=round(rel, 6),
                        confidence_score=round(conf, 6),
                        score_breakdown={
                            "semantic": round(sim, 6),
                            "importance": round(imp, 6),
                            "recency": round(rec, 6),
                            "relevance": round(rel, 6),
                            "confidence": round(conf, 6),
                            "weight_semantic": active_weights.semantic,
                            "weight_importance": active_weights.importance,
                            "weight_recency": active_weights.recency,
                            "weight_relevance": active_weights.relevance,
                            "weight_confidence": active_weights.confidence,
                        },
                    )
                )

        # Sort descending by composite hybrid score
        scored_items.sort(key=lambda item: item.hybrid_score, reverse=True)
        return scored_items[:top_k]

    @staticmethod
    def compute_recency_score(
        created_at: datetime,
        half_life_days: float = 7.0,
        reference_time: Optional[datetime] = None,
    ) -> float:
        """Compute continuous monotonic exponential recency decay in [0.0, 1.0]."""
        ref = reference_time or datetime.now(timezone.utc)
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=timezone.utc)

        delta_seconds = max(0.0, (ref - created_at).total_seconds())
        delta_days = delta_seconds / 86400.0

        if half_life_days <= 0.0:
            return 1.0

        # Exponential decay: S_rec = 2^(-delta_days / half_life)
        score = math.pow(2.0, -delta_days / half_life_days)
        return max(0.0, min(1.0, score))

    @classmethod
    def compute_relevance_score(
        cls,
        query_tokens: Set[str],
        content: str,
        memory_type: Optional[str] = None,
        target_type: Optional[str] = None,
    ) -> float:
        """Compute lexical overlap and domain affinity score in [0.0, 1.0]."""
        if not query_tokens:
            return 0.0

        content_tokens = cls._tokenize(content)
        if not content_tokens:
            return 0.0

        intersection = query_tokens.intersection(content_tokens)
        union = query_tokens.union(content_tokens)

        # Jaccard lexical overlap
        jaccard = len(intersection) / len(union) if union else 0.0

        # Term coverage (percentage of query terms found in content)
        coverage = len(intersection) / len(query_tokens)

        base_score = 0.5 * jaccard + 0.5 * coverage

        # Type affinity boost if matching target type
        if target_type and memory_type and memory_type == target_type:
            base_score = min(1.0, base_score + 0.1)

        return max(0.0, min(1.0, base_score))

    @staticmethod
    def _tokenize(text: str) -> Set[str]:
        """Extract normalized alphanumeric word tokens."""
        return set(re.findall(r"\b\w{2,}\b", text.lower()))
