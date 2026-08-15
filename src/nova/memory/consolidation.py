"""Context token budgeting, deduplication, and non-destructive memory consolidation engine."""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, ConfigDict, Field

from nova.memory.models import MemoryItem, MemoryItemCreate, MemoryStatus, MemoryType
from nova.memory.retrieval import ScoredMemoryItem
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.memory.vector_store import VectorStore

logger = logging.getLogger("nova.memory.consolidation")


class BudgetFitResult(BaseModel):
    """Result of context budgeting containing selected items and token telemetry."""

    items: List[ScoredMemoryItem] = Field(default_factory=list, description="Selected ranked memories within budget.")
    total_tokens: int = Field(default=0, description="Total estimated token count of selected items.")
    max_budget: int = Field(..., description="Target token budget constraint.")
    dropped_count: int = Field(default=0, description="Number of candidate items omitted due to budget.")
    deduplicated_count: int = Field(default=0, description="Number of duplicate items pruned.")

    model_config = ConfigDict(arbitrary_types_allowed=True)


class ContextBudgetManager:
    """Manager enforcing strict token budget limits, deduplication, and context assembly."""

    def __init__(self, chars_per_token: float = 4.0) -> None:
        """Initialize Context Budget Manager.

        Args:
            chars_per_token: Average character to token ratio for fast local estimation.
        """
        self.chars_per_token = max(1.0, chars_per_token)

    def estimate_tokens(self, text: str) -> int:
        """Estimate token count for a text string."""
        cleaned = text.strip()
        if not cleaned:
            return 0
        # Estimate based on whitespace words + character ratio bounds
        words = len(cleaned.split())
        by_chars = math.ceil(len(cleaned) / self.chars_per_token)
        # Combined heuristic: weighted average between word count * 1.3 and char ratio
        estimated = int(0.4 * (words * 1.3) + 0.6 * by_chars)
        return max(1, estimated)

    def deduplicate(
        self,
        items: Sequence[ScoredMemoryItem],
        similarity_threshold: float = 0.80,
    ) -> Tuple[List[ScoredMemoryItem], int]:
        """Prune redundant or near-duplicate memory items while preserving highest scoring representative.

        Args:
            items: Scored memory candidates in descending rank order.
            similarity_threshold: Jaccard word token overlap threshold above which items are considered duplicates.

        Returns:
            Tuple of (deduplicated_list, dropped_duplicate_count).
        """
        if not items:
            return [], 0

        unique_items: List[ScoredMemoryItem] = []
        token_sets: List[Set[str]] = []
        dedup_dropped = 0

        for item in items:
            item_tokens = self._tokenize(item.memory.content)
            is_dup = False

            for seen_tokens in token_sets:
                if not item_tokens or not seen_tokens:
                    continue
                intersection = len(item_tokens.intersection(seen_tokens))
                union = len(item_tokens.union(seen_tokens))
                jaccard = intersection / union if union > 0 else 0.0

                if jaccard >= similarity_threshold:
                    is_dup = True
                    break

            if is_dup:
                dedup_dropped += 1
            else:
                unique_items.append(item)
                token_sets.append(item_tokens)

        return unique_items, dedup_dropped

    def fit_budget(
        self,
        items: Sequence[ScoredMemoryItem],
        max_tokens: int,
        deduplicate_first: bool = True,
        similarity_threshold: float = 0.80,
    ) -> BudgetFitResult:
        """Assemble top-ranked memories strictly within the allocated token budget.

        Args:
            items: Ranked candidate scored memories.
            max_tokens: Maximum token limit.
            deduplicate_first: Whether to deduplicate before packing.
            similarity_threshold: Duplicate similarity threshold.

        Returns:
            BudgetFitResult with selected items and token telemetry.
        """
        if max_tokens <= 0:
            raise ValueError(f"Context token budget must be greater than 0, got {max_tokens}.")

        candidates = list(items)
        dedup_count = 0

        if deduplicate_first:
            candidates, dedup_count = self.deduplicate(candidates, similarity_threshold=similarity_threshold)

        selected: List[ScoredMemoryItem] = []
        accumulated_tokens = 0
        dropped_count = 0

        for item in candidates:
            item_tokens = self.estimate_tokens(item.memory.content)
            if accumulated_tokens + item_tokens <= max_tokens:
                selected.append(item)
                accumulated_tokens += item_tokens
            else:
                dropped_count += 1

        return BudgetFitResult(
            items=selected,
            total_tokens=accumulated_tokens,
            max_budget=max_tokens,
            dropped_count=dropped_count,
            deduplicated_count=dedup_count,
        )

    @staticmethod
    def _tokenize(text: str) -> Set[str]:
        """Extract alphanumeric word tokens for deduplication comparison."""
        return set(re.findall(r"\b\w{2,}\b", text.lower()))


class MemoryConsolidator:
    """Non-destructive memory consolidation engine synthesizing low-value records."""

    def __init__(self, chars_per_token: float = 4.0) -> None:
        """Initialize Memory Consolidator."""
        self.budget_manager = ContextBudgetManager(chars_per_token=chars_per_token)

    async def consolidate_memories(
        self,
        sqlite_store: SQLiteMemoryStore,
        memory_ids: Sequence[str],
        summary_content: Optional[str] = None,
        summary_type: str = MemoryType.SEMANTIC.value,
        vector_store: Optional[VectorStore] = None,
    ) -> MemoryItem:
        """Non-destructively consolidate a group of memory records into a single summary record.

        - Preserves all source memories in SQLite, updating their status to CONSOLIDATED.
        - Stores a complete provenance trace linking source record IDs and timestamps.
        - Creates a new ACTIVE consolidated memory record.

        Args:
            sqlite_store: Authoritative SQLite storage store.
            memory_ids: IDs of records to consolidate (minimum 1).
            summary_content: Optional explicit summary text. If None, auto-synthesized.
            summary_type: Category for consolidated memory (default 'semantic').
            vector_store: Optional VectorStore for immediate index update.

        Returns:
            The newly created consolidated MemoryItem.
        """
        if not memory_ids:
            raise ValueError("Cannot consolidate an empty list of memory IDs.")

        source_records = await sqlite_store.get_many(memory_ids)
        if not source_records:
            raise KeyError(f"None of the requested memory IDs {memory_ids} were found in store.")

        # 1. Synthesize summary text if not provided
        if not summary_content:
            bullet_points = [f"- {m.content.strip()}" for m in source_records]
            summary_content = f"Consolidated summary of {len(source_records)} records:\n" + "\n".join(bullet_points)

        # 2. Compute aggregated metrics
        avg_importance = sum(m.importance for m in source_records) / len(source_records)
        consolidated_importance = round(min(1.0, avg_importance * 1.1), 3)
        min_confidence = min(m.confidence for m in source_records)

        now = datetime.now(timezone.utc)
        provenance = {
            "consolidation_type": "summary",
            "consolidated_at": now.isoformat(),
            "source_count": len(source_records),
            "source_ids": [m.id for m in source_records],
            "source_types": list({m.type for m in source_records}),
        }

        # 3. Create the new consolidated record
        new_item = await sqlite_store.create(
            MemoryItemCreate(
                content=summary_content,
                type=summary_type,
                importance=consolidated_importance,
                confidence=min_confidence,
                provenance=provenance,
                source_type="consolidation_engine",
                status=MemoryStatus.ACTIVE,
                is_simulation=any(m.is_simulation for m in source_records),
            )
        )

        # 4. Transition source records to CONSOLIDATED state non-destructively
        for m in source_records:
            m_prov = m.provenance.copy()
            m_prov["consolidated_into_id"] = new_item.id
            m_prov["consolidated_at"] = now.isoformat()
            await sqlite_store.update(
                m.id,
                {
                    "status": MemoryStatus.CONSOLIDATED,
                    "provenance": m_prov,
                },
            )

        # 5. Synchronize outbox if vector store provided
        if vector_store is not None:
            await sqlite_store.sync_outbox(vector_store)

        logger.info(
            "Consolidated %d memories into new record %s (status=ACTIVE)",
            len(source_records),
            new_item.id,
        )
        return new_item

    async def find_consolidation_candidates(
        self,
        sqlite_store: SQLiteMemoryStore,
        max_importance: float = 0.4,
        type_filter: Optional[str] = None,
        limit: int = 50,
    ) -> List[MemoryItem]:
        """Identify candidate records for consolidation based on low importance and active status."""
        candidates = await sqlite_store.query(
            status=MemoryStatus.ACTIVE,
            type=type_filter,
            min_importance=0.0,
            limit=limit,
            order_by="created_at",
            order_desc=False,
        )
        return [m for m in candidates if m.importance <= max_importance]
