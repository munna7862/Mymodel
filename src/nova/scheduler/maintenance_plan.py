"""Read-only selection of verified topics for local maintenance."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from nova.learning.research import MAX_AGE, disputed_indices
from nova.memory.concepts import conflict_forms
from nova.memory.models import MemoryDBModel, MemoryStatus, MemoryType
from nova.memory.recall import DATABASE, recall, contains_controls, indexed_sources, research_reader, research_status
from nova.memory.refresh import historical_sources
from nova.scheduler.discovery import vetted_questions
from nova.scraping.sanitizer import WebSecuritySanitizer

Reason = Literal["dispute", "changed", "expired", "gap", "aging"]
PRIORITY = ("dispute", "changed", "expired", "gap", "aging")


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    interval_minutes: int = Field(60, ge=1, le=10080)
    age_days: int = Field(30, ge=1, le=365)
    cooldown_hours: int = Field(24, ge=1, le=168)
    cycle_limit: int = Field(2, ge=1, le=10)
    daily_limit: int = Field(6, ge=1, le=48)
    online_daily_limit: int = Field(2, ge=0, le=48)
    query_limit: int = Field(2, ge=1, le=2)
    page_limit: int = Field(4, ge=2, le=4)
    max_steps: int = Field(2, ge=1, le=4)
    timeout_seconds: int = Field(120, ge=1, le=600)

    @classmethod
    def load(cls, path: Path) -> Policy:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls.model_validate(config.get("knowledge_maintenance", {}))


class Topic(BaseModel):
    goal: str
    online: bool = False
    reason: Reason
    importance: float
    age_days: int
    ids: set[str] = Field(exclude=True)

    @property
    def key(self) -> str:
        normalized = " ".join(self.goal.casefold().split())
        return hashlib.sha256(normalized.encode()).hexdigest()

    def rank(self) -> tuple[int, float, int, str]:
        return PRIORITY.index(self.reason), -self.importance, -self.age_days, self.key


def _safe(value: str) -> bool:
    if not value.strip() or len(value) > 4096 or not value.isprintable():
        return False
    audit = WebSecuritySanitizer().sanitize(value)
    return audit.is_safe and not audit.injection_detected and audit.sanitized_text == value


async def plan(policy: Policy, questions: tuple[str, ...] = ()) -> list[Topic]:
    """Authorize only operator-supplied strings. Stored goals never become outgoing queries."""
    public = vetted_questions(questions)
    queue = await _local_plan(policy)
    topics = {job.key: job for job in queue}
    for question in public:
        job = Topic(goal=question, online=True, reason="gap", importance=0.5, age_days=0, ids=set())
        prior = topics.get(job.key)
        if prior:
            # Use the operator's spelling even if the saved goal normalizes to the same key.
            prior.goal = question
            prior.online = True
        elif (await recall(question)).status == "empty":
            queue.append(job)
    return sorted(queue, key=Topic.rank)


async def _local_plan(policy: Policy) -> list[Topic]:
    """Return at most one job per normalized goal. Never create a memory database."""
    if not DATABASE.is_file():
        return []
    now = datetime.now(timezone.utc)
    topics: dict[str, Topic] = {}
    candidates: list[Topic] = []
    claims: list[str] = []
    async with research_reader(None, DATABASE) as session:
        if not await session.scalar(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='memories'")):
            return []
        query = select(MemoryDBModel).where(
            research_status(), MemoryDBModel.source_type == "verified_research",
            MemoryDBModel.type == MemoryType.SEMANTIC.value, MemoryDBModel.is_simulation.is_(False),
        ).order_by(MemoryDBModel.id).limit(10001)
        rows = await session.stream_scalars(query.execution_options(yield_per=64))
        count = 0
        async for batch in rows.partitions(64):
            count += len(batch)
            if count > 10000:
                raise ValueError("Research store exceeds the refresh limit.")
            valid = []
            for row in batch:
                try:
                    goal = row.provenance["query"]
                    if (not isinstance(goal, str) or not _safe(goal) or not _safe(row.content)
                            or row.provenance.get("state") != "VERIFIED"):
                        continue
                    sources = historical_sources(row)
                    if any(contains_controls(url) or date > now for url, (date, _) in sources.items()):
                        continue
                    valid.append((row, goal, sources))
                except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
                    continue
            indexed = dict(await indexed_sources(session, {url for _, _, refs in valid for url in refs}))
            for row, goal, sources in valid:
                age = now - min(date for date, _ in sources.values())
                job = Topic(goal=goal, reason="aging", age_days=age.days, importance=row.importance, ids={row.id})
                if row.status == MemoryStatus.CONTRADICTED.value:
                    job.reason = "dispute"
                elif any(indexed.get(url, digest) != digest for url, (_, digest) in sources.items()):
                    job.reason = "changed"
                elif age > MAX_AGE:
                    job.reason = "expired"
                claims.append(row.content)
                candidates.append(job)

    # Classify both sides before filtering young evidence, even across distinct goals.
    disputes = disputed_indices(claims) | disputed_indices(conflict_forms(claims))
    for i, job in enumerate(candidates):
        if i in disputes:
            job.reason = "dispute"
        if job.reason == "aging" and job.age_days < policy.age_days:
            continue
        key = job.key
        previous = topics.get(key)
        if previous is None:
            topics[key] = job
        else:
            previous.ids.update(job.ids)
            previous.importance = max(job.importance, previous.importance)
            previous.age_days = max(job.age_days, previous.age_days)
            if PRIORITY.index(job.reason) < PRIORITY.index(previous.reason):
                previous.reason = job.reason
    return sorted(topics.values(), key=Topic.rank)
