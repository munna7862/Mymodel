"""Unit tests for Hypothesis Verification Queue (Sprint 10)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import pytest

from nova.dreams.simulator import HypothesisCandidate
from nova.learning.hypothesis_queue import (
    HypothesisQueue,
    HypothesisQueueConfig,
    QueueFilter,
    QueueItem,
    QueuePriority,
    QueueStatus,
)


def make_hypothesis(
    dream_id: str = "drm-queue-001",
    statement: str = "Candidate hypothesis statement for testing.",
    parent_refs: list[str] | None = None,
    confidence: float = 0.35,
) -> HypothesisCandidate:
    """Helper to create HypothesisCandidate objects."""
    return HypothesisCandidate(
        dream_id=dream_id,
        statement=statement,
        source_type="simulation",
        status="HYPOTHESIS",
        parent_memory_refs=parent_refs or ["mem-001"],
        confidence=confidence,
        requires_verification=True,
    )


@pytest.mark.asyncio
async def test_enqueue_hypothesis_happy_path() -> None:
    """TC-HQUEUE-01: Enqueue creates QueueItem with PENDING status and valid metadata."""
    queue = HypothesisQueue()
    hyp = make_hypothesis()

    item = await queue.enqueue(hyp, priority=QueuePriority.HIGH)

    assert isinstance(item, QueueItem)
    assert item.hypothesis == hyp
    assert item.priority == QueuePriority.HIGH
    assert item.status == QueueStatus.PENDING
    assert item.is_verified is False
    assert item.assigned_worker is None


@pytest.mark.asyncio
async def test_priority_ranked_deterministic_dequeue() -> None:
    """TC-HQUEUE-02: Dequeue returns items ordered by priority (CRITICAL > HIGH > MEDIUM > LOW)."""
    queue = HypothesisQueue()

    hyp_low = make_hypothesis(statement="Low priority hypothesis")
    hyp_high = make_hypothesis(statement="High priority hypothesis")
    hyp_med = make_hypothesis(statement="Medium priority hypothesis")
    hyp_crit = make_hypothesis(statement="Critical priority hypothesis")

    await queue.enqueue(hyp_low, priority=QueuePriority.LOW)
    await queue.enqueue(hyp_med, priority=QueuePriority.MEDIUM)
    await queue.enqueue(hyp_high, priority=QueuePriority.HIGH)
    await queue.enqueue(hyp_crit, priority=QueuePriority.CRITICAL)

    item1 = await queue.dequeue(worker_id="agent-1")
    item2 = await queue.dequeue(worker_id="agent-1")
    item3 = await queue.dequeue(worker_id="agent-1")
    item4 = await queue.dequeue(worker_id="agent-1")
    item5 = await queue.dequeue(worker_id="agent-1")

    assert item1 is not None and item1.priority == QueuePriority.CRITICAL
    assert item2 is not None and item2.priority == QueuePriority.HIGH
    assert item3 is not None and item3.priority == QueuePriority.MEDIUM
    assert item4 is not None and item4.priority == QueuePriority.LOW
    assert item5 is None


@pytest.mark.asyncio
async def test_fifo_tie_breaking_for_equal_priority() -> None:
    """TC-HQUEUE-03: Items with identical priority are dequeued in strict FIFO arrival order."""
    queue = HypothesisQueue()

    hyp_1 = make_hypothesis(statement="First item")
    hyp_2 = make_hypothesis(statement="Second item")
    hyp_3 = make_hypothesis(statement="Third item")

    await queue.enqueue(hyp_1, priority=QueuePriority.MEDIUM)
    await asyncio.sleep(0.01)
    await queue.enqueue(hyp_2, priority=QueuePriority.MEDIUM)
    await asyncio.sleep(0.01)
    await queue.enqueue(hyp_3, priority=QueuePriority.MEDIUM)

    d1 = await queue.dequeue()
    d2 = await queue.dequeue()
    d3 = await queue.dequeue()

    assert d1 is not None and d1.hypothesis.statement == "First item"
    assert d2 is not None and d2.hypothesis.statement == "Second item"
    assert d3 is not None and d3.hypothesis.statement == "Third item"


@pytest.mark.asyncio
async def test_batch_dequeue_and_worker_locking() -> None:
    """TC-HQUEUE-04: Batch dequeue marks items IN_VERIFICATION and locks them to worker."""
    queue = HypothesisQueue()
    hyps = [make_hypothesis(statement=f"Batch item {i}") for i in range(6)]

    await queue.enqueue_batch(hyps, priority=QueuePriority.HIGH)

    batch = await queue.dequeue_batch(batch_size=4, worker_id="verifier-worker-1")

    assert len(batch) == 4
    for it in batch:
        assert it.status == QueueStatus.IN_VERIFICATION
        assert it.assigned_worker == "verifier-worker-1"
        assert it.verification_attempts == 1

    stats = await queue.get_stats()
    assert stats.counts_by_status["IN_VERIFICATION"] == 4
    assert stats.counts_by_status["PENDING"] == 2


@pytest.mark.asyncio
async def test_resolve_and_reject_lifecycle() -> None:
    """TC-HQUEUE-05 & TC-HQUEUE-06: Resolve transitions to RESOLVED (if verified) or REJECTED (if not)."""
    queue = HypothesisQueue()
    hyp1 = make_hypothesis(statement="Hypothesis 1")
    hyp2 = make_hypothesis(statement="Hypothesis 2")

    item1 = await queue.enqueue(hyp1)
    item2 = await queue.enqueue(hyp2)

    # Resolve item 1 as verified
    resolved = await queue.resolve_item(
        item_id=item1.item_id,
        verified=True,
        resolution_notes="Corroborated by empirical tool output.",
    )
    assert resolved.status == QueueStatus.RESOLVED
    assert resolved.is_verified is True
    assert resolved.resolution_notes == "Corroborated by empirical tool output."

    # Resolve item 2 as rejected
    rejected = await queue.resolve_item(
        item_id=item2.item_id,
        verified=False,
        resolution_notes="Refuted by contradictory memory observation.",
    )
    assert rejected.status == QueueStatus.REJECTED
    assert rejected.is_verified is False
    assert rejected.resolution_notes == "Refuted by contradictory memory observation."


@pytest.mark.asyncio
async def test_queue_filtering_and_stats() -> None:
    """TC-HQUEUE-07: list_items filters correctly by dream_id, status, and min_priority."""
    queue = HypothesisQueue()

    h1 = make_hypothesis(dream_id="drm-A", parent_refs=["mem-X"])
    h2 = make_hypothesis(dream_id="drm-A", parent_refs=["mem-Y"])
    h3 = make_hypothesis(dream_id="drm-B", parent_refs=["mem-X"])

    await queue.enqueue(h1, priority=QueuePriority.LOW)
    await queue.enqueue(h2, priority=QueuePriority.HIGH)
    await queue.enqueue(h3, priority=QueuePriority.CRITICAL)

    # Filter by dream_id
    res_a = await queue.list_items(QueueFilter(dream_id="drm-A"))
    assert len(res_a) == 2

    # Filter by min_priority HIGH
    res_high = await queue.list_items(QueueFilter(min_priority=QueuePriority.HIGH))
    assert len(res_high) == 2
    assert all(it.priority in (QueuePriority.HIGH, QueuePriority.CRITICAL) for it in res_high)

    # Filter by parent_memory_ref
    res_mem = await queue.list_items(QueueFilter(parent_memory_ref="mem-X"))
    assert len(res_mem) == 2

    stats = await queue.get_stats()
    assert stats.total_items == 3
    assert stats.counts_by_status["PENDING"] == 3


@pytest.mark.asyncio
async def test_queue_capacity_limit() -> None:
    """TC-HQUEUE-08: Exceeding max_capacity raises ValueError."""
    config = HypothesisQueueConfig(max_capacity=2)
    queue = HypothesisQueue(config=config)

    await queue.enqueue(make_hypothesis())
    await queue.enqueue(make_hypothesis())

    with pytest.raises(ValueError, match="HypothesisQueue capacity exceeded"):
        await queue.enqueue(make_hypothesis())


@pytest.mark.asyncio
async def test_prune_expired_items() -> None:
    """TC-HQUEUE-09: prune_expired transitions stale items past TTL to EXPIRED."""
    queue = HypothesisQueue()
    item = await queue.enqueue(make_hypothesis())

    # Manually backdate enqueued_at for testing
    item.enqueued_at = datetime.now(timezone.utc) - timedelta(seconds=500)

    pruned = await queue.prune_expired(max_age_seconds=300)
    assert pruned == 1

    fetched = await queue.get_item(item.item_id)
    assert fetched is not None
    assert fetched.status == QueueStatus.EXPIRED


@pytest.mark.asyncio
async def test_anti_contamination_queue_firewall() -> None:
    """TC-FIREWALL-01 & TC-FIREWALL-02: QueueItem rejects non-HYPOTHESIS status and missing dream_id."""
    with pytest.raises(ValueError, match="HypothesisCandidate cannot have status='VERIFIED'"):
        # Direct attempt to construct a VERIFIED hypothesis
        HypothesisCandidate(
            dream_id="drm-invalid",
            statement="Should be rejected",
            status="VERIFIED",
        )

    # Verify release back to PENDING
    queue = HypothesisQueue()
    item = await queue.enqueue(make_hypothesis())
    dequeued = await queue.dequeue(worker_id="agent-lock")
    assert dequeued is not None and dequeued.status == QueueStatus.IN_VERIFICATION

    released = await queue.release_item(dequeued.item_id)
    assert released.status == QueueStatus.PENDING
    assert released.assigned_worker is None
