"""Durable Priority Hypothesis Queue and Verification Router for Project NOVA.

Manages unverified candidate hypotheses derived from dream reflections and simulations,
enforcing deterministic priority routing and preventing unauthorized promotion to verified factual memory.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Union
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from nova.dreams.simulator import HypothesisCandidate

logger = logging.getLogger("nova.learning.hypothesis_queue")


class QueuePriority(str, Enum):
    """Priority levels for hypothesis verification scheduling."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"

    @property
    def weight(self) -> int:
        weights = {
            QueuePriority.CRITICAL: 4,
            QueuePriority.HIGH: 3,
            QueuePriority.MEDIUM: 2,
            QueuePriority.LOW: 1,
        }
        return weights.get(self, 2)


class QueueStatus(str, Enum):
    """Lifecycle states of a hypothesis item inside the verification queue."""

    PENDING = "PENDING"
    IN_VERIFICATION = "IN_VERIFICATION"
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class QueueItem(BaseModel):
    """A scheduled hypothesis entry in the verification pipeline."""

    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(default_factory=lambda: f"item-{uuid4().hex[:10]}", description="Unique queue entry identifier.")
    hypothesis: HypothesisCandidate = Field(..., description="The unverified hypothesis candidate payload.")
    priority: QueuePriority = Field(default=QueuePriority.MEDIUM, description="Dispatch priority.")
    status: QueueStatus = Field(default=QueueStatus.PENDING, description="Current verification state.")
    assigned_worker: Optional[str] = Field(default=None, description="Worker or agent currently evaluating item.")
    enqueued_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when hypothesis was enqueued.",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when status was last modified.",
    )
    verification_attempts: int = Field(default=0, ge=0, description="Number of times dispatched for evaluation.")
    resolution_notes: Optional[str] = Field(default=None, description="Notes, citations, or reason for resolution/rejection.")
    is_verified: bool = Field(default=False, description="Whether the hypothesis was confirmed by external verification.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Custom routing metadata.")

    @field_validator("hypothesis")
    @classmethod
    def validate_hypothesis_safety(cls, v: HypothesisCandidate) -> HypothesisCandidate:
        if v.status.upper() in ("VERIFIED", "FACT", "VERIFIED_FACT"):
            raise ValueError(f"Cannot enqueue hypothesis with status='{v.status}'. Must be HYPOTHESIS.")
        if not v.dream_id:
            raise ValueError("Hypothesis must contain valid dream_id provenance.")
        return v


class QueueFilter(BaseModel):
    """Criteria for querying and filtering the hypothesis queue."""

    model_config = ConfigDict(extra="forbid")

    dream_id: Optional[str] = Field(default=None, description="Filter by origin dream ID.")
    status: Optional[QueueStatus] = Field(default=None, description="Filter by queue status.")
    min_priority: Optional[QueuePriority] = Field(default=None, description="Minimum priority threshold.")
    parent_memory_ref: Optional[str] = Field(default=None, description="Filter by parent memory ID reference.")
    limit: int = Field(default=50, ge=1, le=500, description="Max items to retrieve.")
    offset: int = Field(default=0, ge=0, description="Pagination offset.")


class QueueStats(BaseModel):
    """Aggregate health and throughput metrics for the hypothesis queue."""

    model_config = ConfigDict(extra="forbid")

    total_items: int = Field(default=0, ge=0, description="Total items in queue storage.")
    counts_by_status: Dict[str, int] = Field(default_factory=dict, description="Count breakdown by status.")
    counts_by_priority: Dict[str, int] = Field(default_factory=dict, description="Count breakdown by priority.")
    oldest_pending_age_seconds: Optional[float] = Field(default=None, description="Age in seconds of oldest pending item.")


class HypothesisQueueConfig(BaseModel):
    """Configuration guardrails for hypothesis queue capacity and timeouts."""

    model_config = ConfigDict(extra="forbid")

    max_capacity: int = Field(default=1000, ge=10, le=50000, description="Maximum stored queue capacity.")
    default_priority: QueuePriority = Field(default=QueuePriority.MEDIUM, description="Default priority for new items.")
    lock_timeout_seconds: float = Field(default=300.0, ge=1.0, description="Timeout before in-verification locks expire.")
    item_ttl_seconds: Optional[float] = Field(default=None, ge=1.0, description="Optional TTL after which unverified items expire.")


class HypothesisQueue:
    """Async-safe, priority-ranked queue for unverified candidate hypotheses."""

    def __init__(self, config: Optional[HypothesisQueueConfig] = None) -> None:
        """Initialize the Hypothesis Queue.

        Args:
            config: Optional configuration settings.
        """
        self.config = config or HypothesisQueueConfig()
        self._items: Dict[str, QueueItem] = {}
        self._lock = asyncio.Lock()

    async def enqueue(
        self,
        hypothesis: HypothesisCandidate,
        priority: Optional[QueuePriority] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> QueueItem:
        """Enqueue an unverified hypothesis candidate into the verification pipeline.

        Args:
            hypothesis: HypothesisCandidate to schedule.
            priority: Scheduling priority (defaults to config default).
            metadata: Optional additional metadata.

        Returns:
            The created QueueItem.
        """
        async with self._lock:
            if len(self._items) >= self.config.max_capacity:
                raise ValueError(f"HypothesisQueue capacity exceeded (max {self.config.max_capacity} items).")

            item = QueueItem(
                hypothesis=hypothesis,
                priority=priority or self.config.default_priority,
                status=QueueStatus.PENDING,
                metadata=metadata or {},
            )
            self._items[item.item_id] = item
            logger.debug("Enqueued hypothesis item %s with priority %s", item.item_id, item.priority.value)
            return item

    async def enqueue_batch(
        self,
        hypotheses: Sequence[HypothesisCandidate],
        priority: Optional[QueuePriority] = None,
    ) -> List[QueueItem]:
        """Enqueue multiple candidate hypotheses atomically.

        Args:
            hypotheses: Sequence of HypothesisCandidate objects.
            priority: Scheduling priority for the batch.

        Returns:
            List of created QueueItem instances.
        """
        async with self._lock:
            if len(self._items) + len(hypotheses) > self.config.max_capacity:
                raise ValueError(f"Batch exceeds HypothesisQueue capacity (max {self.config.max_capacity} items).")

            items: List[QueueItem] = []
            for h in hypotheses:
                item = QueueItem(
                    hypothesis=h,
                    priority=priority or self.config.default_priority,
                    status=QueueStatus.PENDING,
                )
                self._items[item.item_id] = item
                items.append(item)
            return items

    async def dequeue(self, worker_id: Optional[str] = None) -> Optional[QueueItem]:
        """Retrieve and lock the highest-priority pending hypothesis item.

        Ordering is strictly deterministic:
        1. Priority weight descending (CRITICAL > HIGH > MEDIUM > LOW)
        2. Timestamp ascending (FIFO)

        Args:
            worker_id: Optional identifier of the worker/agent claiming the task.

        Returns:
            The claimed QueueItem or None if queue has no pending items.
        """
        async with self._lock:
            pending_items = [
                item for item in self._items.values()
                if item.status == QueueStatus.PENDING or self._is_lock_expired(item)
            ]

            if not pending_items:
                return None

            # Sort deterministically: priority descending, timestamp ascending
            sorted_items = sorted(
                pending_items,
                key=lambda x: (-x.priority.weight, x.enqueued_at),
            )

            target = sorted_items[0]
            target.status = QueueStatus.IN_VERIFICATION
            target.assigned_worker = worker_id or "default_worker"
            target.verification_attempts += 1
            target.updated_at = datetime.now(timezone.utc)
            return target

    async def dequeue_batch(
        self,
        batch_size: int = 5,
        worker_id: Optional[str] = None,
    ) -> List[QueueItem]:
        """Retrieve and lock a batch of highest-priority pending items.

        Args:
            batch_size: Maximum items to dequeue.
            worker_id: Optional worker identifier.

        Returns:
            List of locked QueueItems.
        """
        async with self._lock:
            pending_items = [
                item for item in self._items.values()
                if item.status == QueueStatus.PENDING or self._is_lock_expired(item)
            ]

            if not pending_items:
                return []

            sorted_items = sorted(
                pending_items,
                key=lambda x: (-x.priority.weight, x.enqueued_at),
            )

            batch = sorted_items[:batch_size]
            now = datetime.now(timezone.utc)
            for item in batch:
                item.status = QueueStatus.IN_VERIFICATION
                item.assigned_worker = worker_id or "default_worker"
                item.verification_attempts += 1
                item.updated_at = now

            return batch

    async def resolve_item(
        self,
        item_id: str,
        verified: bool,
        resolution_notes: str = "",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> QueueItem:
        """Resolve a hypothesis item following verification evaluation.

        Args:
            item_id: ID of the QueueItem to resolve.
            verified: True if externally verified, False if refuted/unsubstantiated.
            resolution_notes: Rationale or evidence references.
            metadata: Optional additional metadata.

        Returns:
            Updated QueueItem.
        """
        async with self._lock:
            item = self._items.get(item_id)
            if not item:
                raise KeyError(f"Queue item '{item_id}' not found.")

            item.status = QueueStatus.RESOLVED if verified else QueueStatus.REJECTED
            item.is_verified = verified
            item.resolution_notes = resolution_notes
            item.assigned_worker = None
            item.updated_at = datetime.now(timezone.utc)
            if metadata:
                item.metadata.update(metadata)

            logger.info("Resolved hypothesis queue item %s with status=%s", item_id, item.status.value)
            return item

    async def release_item(self, item_id: str) -> QueueItem:
        """Release a locked item back to PENDING state."""
        async with self._lock:
            item = self._items.get(item_id)
            if not item:
                raise KeyError(f"Queue item '{item_id}' not found.")

            if item.status == QueueStatus.IN_VERIFICATION:
                item.status = QueueStatus.PENDING
                item.assigned_worker = None
                item.updated_at = datetime.now(timezone.utc)
            return item

    async def get_item(self, item_id: str) -> Optional[QueueItem]:
        """Fetch a specific queue item by ID."""
        async with self._lock:
            return self._items.get(item_id)

    async def list_items(self, filter_spec: Optional[QueueFilter] = None) -> List[QueueItem]:
        """List queue items matching optional filter criteria."""
        async with self._lock:
            items = list(self._items.values())

            if filter_spec:
                if filter_spec.dream_id is not None:
                    items = [it for it in items if it.hypothesis.dream_id == filter_spec.dream_id]
                if filter_spec.status is not None:
                    items = [it for it in items if it.status == filter_spec.status]
                if filter_spec.min_priority is not None:
                    min_weight = filter_spec.min_priority.weight
                    items = [it for it in items if it.priority.weight >= min_weight]
                if filter_spec.parent_memory_ref is not None:
                    items = [it for it in items if filter_spec.parent_memory_ref in it.hypothesis.parent_memory_refs]

                # Deterministic sorting
                items = sorted(items, key=lambda x: (-x.priority.weight, x.enqueued_at))
                start = filter_spec.offset
                end = start + filter_spec.limit
                return items[start:end]

            return sorted(items, key=lambda x: (-x.priority.weight, x.enqueued_at))

    async def get_stats(self) -> QueueStats:
        """Calculate queue status and priority distribution statistics."""
        async with self._lock:
            total = len(self._items)
            status_counts: Dict[str, int] = {st.value: 0 for st in QueueStatus}
            priority_counts: Dict[str, int] = {pr.value: 0 for pr in QueuePriority}
            oldest_pending: Optional[float] = None
            now = datetime.now(timezone.utc)

            for item in self._items.values():
                status_counts[item.status.value] = status_counts.get(item.status.value, 0) + 1
                priority_counts[item.priority.value] = priority_counts.get(item.priority.value, 0) + 1

                if item.status == QueueStatus.PENDING:
                    age = (now - item.enqueued_at).total_seconds()
                    if oldest_pending is None or age > oldest_pending:
                        oldest_pending = age

            return QueueStats(
                total_items=total,
                counts_by_status=status_counts,
                counts_by_priority=priority_counts,
                oldest_pending_age_seconds=oldest_pending,
            )

    async def prune_expired(self, max_age_seconds: Optional[float] = None) -> int:
        """Mark stale pending items as EXPIRED if past the TTL threshold."""
        ttl = max_age_seconds or self.config.item_ttl_seconds
        if ttl is None:
            return 0

        async with self._lock:
            pruned_count = 0
            now = datetime.now(timezone.utc)
            for item in self._items.values():
                if item.status in (QueueStatus.PENDING, QueueStatus.IN_VERIFICATION):
                    age = (now - item.enqueued_at).total_seconds()
                    if age >= ttl:
                        item.status = QueueStatus.EXPIRED
                        item.assigned_worker = None
                        item.updated_at = now
                        pruned_count += 1
            return pruned_count

    async def clear(self) -> None:
        """Purge all items from the queue."""
        async with self._lock:
            self._items.clear()

    def _is_lock_expired(self, item: QueueItem) -> bool:
        """Check if an item in IN_VERIFICATION has exceeded its lock timeout."""
        if item.status != QueueStatus.IN_VERIFICATION:
            return False
        age = (datetime.now(timezone.utc) - item.updated_at).total_seconds()
        return age >= self.config.lock_timeout_seconds
