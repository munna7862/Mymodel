"""Atomic, evidence-driven revision of previously verified research."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from itertools import combinations
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from nova.learning.research import MAX_AGE, claims_conflict, supported_at
from nova.learning.schemas import EvidenceReference
from nova.memory import concepts
from nova.memory.models import (
    EmbeddingOutboxDBModel, MemoryDBModel, MemoryItem, MemoryItemCreate,
    MemoryStatus, MemoryType, OutboxAction, OutboxStatus,
)
from nova.memory.recall import (
    DATABASE, MAX_CANDIDATES, assess_claim, indexed_sources, recall_terms, research_reader, research_status,
)
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.training.candidate_collector import CandidateCollector


class RefreshSummary(BaseModel):
    reconfirmed: int = 0
    corrected: int = 0
    disputed: int = 0
    skipped: int = 0

    @property
    def saved(self) -> int:
        return self.reconfirmed + self.corrected + self.disputed

    def display(self) -> str:
        return (f"Refresh: {self.reconfirmed} reconfirmed, {self.corrected} corrected, "
                f"{self.disputed} disputed, {self.skipped} skipped.")


def _related(a: str, b: str) -> bool:
    if a.casefold() == b.casefold():
        return True
    if not claims_conflict(a, b):
        return False
    # The verifier deliberately flags more possible conflicts than we may retire.
    # Distinct identifiers, dates and time series must retain their own histories.
    if re.findall(r"\d+", a) == re.findall(r"\d+", b):
        return True
    count = r"(.+ (?:has|have|contains|includes|operates|employs) )\d+( [a-z]+s)"
    left, right = re.fullmatch(count, a.casefold()), re.fullmatch(count, b.casefold())
    return bool(left and right and left.groups() == right.groups())


def historical_sources(row: MemoryDBModel) -> dict[str, tuple[datetime, str]]:
    """Older records may have expired. Check their original evidence before linking."""
    data = row.provenance
    if (not row.source_id or data["lineage"] != CandidateCollector.research_lineage(
            row.source_id, data["query"], row.content)):
        raise ValueError("Invalid previous lineage")
    refs = [EvidenceReference.model_validate(ref) for ref in data["evidence"]]
    sources = {ref.uri: (datetime.fromisoformat(ref.metadata["fetched_at"]), ref.metadata["content_hash"])
               for ref in refs}
    if not 2 <= len(sources) == len(refs) <= 9 or not supported_at(
            row.content, refs, max(date for date, _ in sources.values())):
        raise ValueError("Invalid previous evidence")
    return sources


def _queue(session: AsyncSession, key: str, action: OutboxAction) -> None:
    session.add(EmbeddingOutboxDBModel(memory_id=key, action=action.value, status=OutboxStatus.PENDING.value))


async def _revise(session: AsyncSession, new: MemoryItem, previous: list[MemoryDBModel],
                  now: datetime, summary: RefreshSummary) -> None:
    if not previous:
        summary.skipped += 1
        return
    refs = new.provenance["evidence"]
    digests = {ref["uri"]: ref["metadata"]["content_hash"] for ref in refs}
    indexed = await indexed_sources(session, set(digests))
    fresh, _ = assess_claim(new, now, timedelta(days=30), indexed)
    if not fresh:
        summary.skipped += 1
        return

    corrected = disputed = False
    reasons: set[str] = set()
    for old in previous:
        try:
            sources = historical_sources(old)
            latest = max(date for date, _ in sources.values())
            if old.source_id == new.source_id or fresh.oldest <= latest:
                summary.skipped += 1
                return
        except (KeyError, AttributeError, ValueError, TypeError, OverflowError):
            summary.skipped += 1
            return
        if old.content.casefold() != new.content.casefold():
            corrected = True
            # Recency alone cannot overrule still-current independent publishers.
            revised = all(url in digests and digests[url] != digest for url, (_, digest) in sources.items())
            if revised:
                reasons.add("previous sources revised")
            elif now - latest > MAX_AGE:
                reasons.add("previous evidence expired")
            else:
                disputed = True
                reasons.add("current sources disagree")
        else:
            reasons.add("newer corroboration")

    if disputed:
        # Preserve both sides for recall's conflict gate. Do not multiply duplicate rivals.
        if any(row.content.casefold() == new.content.casefold() for row in previous):
            summary.skipped += 1
            return
        for old in previous:
            old.status = MemoryStatus.CONTRADICTED.value
            old.provenance = {**old.provenance, "refresh_pending": True}
            old.updated_at = now
            _queue(session, old.id, OutboxAction.DELETE)
        new.status = MemoryStatus.CONTRADICTED
        new.provenance["refresh_pending"] = True
        summary.disputed += 1
        decision = "disputed"
    else:
        parent = max(previous, key=lambda row: (row.version, row.created_at, row.id))
        new.version = parent.version + 1
        new.supersedes_id = parent.id
        for old in previous:
            old.status = MemoryStatus.SUPERSEDED.value
            old.updated_at = now
            _queue(session, old.id, OutboxAction.DELETE)
        if corrected:
            summary.corrected += 1
            decision = "corrected"
        else:
            summary.reconfirmed += 1
            decision = "reconfirmed"

    new.provenance["refresh"] = {
        "decision": decision, "reasons": sorted(reasons), "at": now.isoformat(), "previous": [row.id for row in previous],
    }
    session.add(new.to_orm_model())
    if not disputed:
        _queue(session, new.id, OutboxAction.UPSERT)


async def refresh_verified(store: SQLiteMemoryStore, items: list[MemoryItemCreate], *,
                           target_ids: frozenset[str] | None = None) -> RefreshSummary:
    """Serialize competing refreshes before reading predecessors. Never edit an old claim."""
    if not items or len(items) > 16:
        return RefreshSummary(skipped=len(items))
    forms = concepts.conflict_forms([item.content for item in items])
    if any(_related(a.content, b.content) or claims_conflict(x, y)
           for (a, x), (b, y) in combinations(zip(items, forms), 2)):
        return RefreshSummary(skipped=len(items))

    summary = RefreshSummary()
    async with store.transaction() as session:
        await session.execute(text("BEGIN IMMEDIATE"))
        # Inspect text first. Load full evidence only for directly related candidates.
        rows = (await session.execute(select(MemoryDBModel.id, MemoryDBModel.content).where(
            MemoryDBModel.source_type == "verified_research",
            MemoryDBModel.type == MemoryType.SEMANTIC.value,
            research_status(),
            MemoryDBModel.is_simulation.is_(False),
        ).limit(10001))).all()
        if len(rows) > 10000:
            return RefreshSummary(skipped=len(items))
        groups = [[key for key, content in rows if _related(content, item.content)] for item in items]
        keys = [key for group in groups for key in group]
        if len(set(keys)) != len(keys) or len(keys) > MAX_CANDIDATES:
            return RefreshSummary(skipped=len(items))
        records = await session.scalars(select(MemoryDBModel).where(MemoryDBModel.id.in_(keys)))
        prior = {row.id: row for row in records}
        now = datetime.now(timezone.utc)
        for candidate, group in zip(items, groups):
            # A scheduled mission may only revise a group that still contains
            # one of the records selected before generation started.
            if target_ids is not None and target_ids.isdisjoint(group):
                summary.skipped += 1
                continue
            await _revise(session, MemoryItem(**candidate.model_dump()), [prior[k] for k in group], now, summary)
    return summary


async def discover_verified(goal: str, items: list[MemoryItemCreate]) -> int:
    """Insert only fresh, directly relevant new findings. Never replace an existing claim here."""
    terms = recall_terms(concepts.normalize(goal))
    if not 1 <= len(terms) <= 8 or not 1 <= len(items) <= 16:
        return 0
    query = concepts.query(terms, [], goal)
    candidates = []
    for item in items:
        features = set(recall_terms(item.content) + recall_terms(query.expand(item.content)))
        if (item.provenance.get("query") == goal and item.type == MemoryType.SEMANTIC.value
                and len(query.overlap(features)) == len(terms)):
            candidates.append(MemoryItem(**item.model_dump()))
    if not candidates:
        return 0

    store = SQLiteMemoryStore(db_url=f"sqlite+aiosqlite:///{DATABASE}")
    try:
        await store.initialize()
        async with store.transaction() as session:
            await session.execute(text("BEGIN IMMEDIATE"))
            existing = list(await session.scalars(select(MemoryDBModel.content).where(
                MemoryDBModel.source_type == "verified_research",
                MemoryDBModel.type == MemoryType.SEMANTIC.value,
                research_status(), MemoryDBModel.is_simulation.is_(False),
            ).limit(10001)))
            if len(existing) > 10000:
                return 0
            # A manual mission may have committed during search. Compare both raw and
            # concept forms under the write lock, including quarantined disagreements.
            claims = existing + [item.content for item in candidates]
            forms = concepts.conflict_forms(claims)
            now = datetime.now(timezone.utc)
            for i, item in enumerate(candidates, len(existing)):
                if any(item.content.casefold() == claims[j].casefold() or forms[i] == forms[j]
                       or claims_conflict(item.content, claims[j]) or claims_conflict(forms[i], forms[j])
                       for j in range(i)):
                    return 0
                refs = item.provenance["evidence"]
                indexed = await indexed_sources(session, {ref["uri"] for ref in refs})
                fresh, _ = assess_claim(item, now, timedelta(days=30), indexed)
                if not fresh:
                    return 0
            for item in candidates:
                item.provenance["refresh"] = {
                    "decision": "discovered", "reasons": ["independent web evidence"],
                    "at": now.isoformat(), "previous": [],
                }
                session.add(item.to_orm_model())
                _queue(session, item.id, OutboxAction.UPSERT)
        return len(candidates)
    finally:
        await store.close()


class Revision(BaseModel):
    id: str
    version: int
    mission: str | None
    claim: str
    sources: list[str]


def _revision(row: MemoryDBModel) -> Revision:
    urls = [urlsplit(ref["uri"])._replace(query="", fragment="").geturl()
            for ref in row.provenance["evidence"]]
    return Revision(id=row.id, version=row.version, mission=row.source_id, claim=row.content, sources=urls)


class HistoryEntry(BaseModel):
    at: datetime
    decision: str
    reasons: list[str]
    previous: list[Revision]
    finding: Revision


async def history(limit: int) -> list[dict[str, Any]]:
    if not DATABASE.is_file():
        return []
    async with research_reader(None, DATABASE) as session:
        if not await session.scalar(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='memories'")):
            return []
        research = select(MemoryDBModel).where(
            MemoryDBModel.source_type == "verified_research",
            MemoryDBModel.type == MemoryType.SEMANTIC.value,
            MemoryDBModel.is_simulation.is_(False),
        )
        rows = await session.scalars(research.where(
            MemoryDBModel.provenance_raw.contains('"refresh"')
        ).order_by(MemoryDBModel.created_at.desc()).limit(limit))
        entries = []
        for row in rows.all():
            change = row.provenance.get("refresh")
            if not change:
                continue
            previous = await session.scalars(research.where(MemoryDBModel.id.in_(change["previous"])))
            entries.append(HistoryEntry(at=change["at"], decision=change["decision"],
                                        reasons=change.get("reasons", []),
                                        previous=[_revision(old) for old in previous],
                                        finding=_revision(row)).model_dump(mode="json"))
        return entries
