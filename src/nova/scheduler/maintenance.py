"""Opt-in, serial knowledge refresh with durable attempt accounting."""
from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing, suppress
from datetime import datetime, timezone
from typing import AsyncIterator, Literal

from pydantic import BaseModel, Field

from nova.memory.recall import DATABASE, local_provider
from nova.memory.refresh import RefreshSummary
from nova.model.ollama import OllamaProvider
from nova.orchestrator.mission import MissionStatus, ResearchMissionRunner, save_verified
from nova.scheduler.maintenance_plan import Policy, Reason, Topic, plan
from nova.scheduler.resource_manager import ResourceGovernor

LEDGER = DATABASE.with_name("maintenance.db")
LOCK = DATABASE.with_name("maintenance-lock.db")
POLL_SECONDS = 2.0
Outcome = Literal["running", "completed", "no_change", "failed", "timeout", "interrupted", "cancelled"]


class Attempt(BaseModel):
    started: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reason: Reason
    outcome: Outcome = "running"
    changes: RefreshSummary = Field(default_factory=RefreshSummary)
    mission_id: str | None = None


class Cycle(BaseModel):
    checked: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    state: Literal["idle", "busy", "deferred", "provider_blocked", "daily_limit", "cooldown",
                   "completed", "running", "error", "cancelled"] = "idle"
    due: int = 0
    attempts: int = 0
    reasons: list[str] = Field(default_factory=list)


class Status(BaseModel):
    last: Cycle | None = None
    recent: list[Attempt] = Field(default_factory=list)


def status() -> Status:
    """No prompts, source text or internal exception details leave the ledger."""
    if not LEDGER.is_file():
        return Status()
    with closing(sqlite3.connect(LEDGER.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT report FROM cycle WHERE id=1").fetchone()
        recent = db.execute("SELECT report FROM attempts ORDER BY id DESC LIMIT 20")
        return Status(last=Cycle.model_validate_json(row[0]) if row else None,
                      recent=[Attempt.model_validate_json(r[0]) for r in recent])


def _record(db: sqlite3.Connection, cycle: Cycle) -> Cycle:
    db.execute("INSERT OR REPLACE INTO cycle VALUES (1, ?)", (cycle.model_dump_json(),))
    return cycle


def _initialize(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cycle(id INTEGER PRIMARY KEY, report TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS attempts(id INTEGER PRIMARY KEY, topic TEXT NOT NULL,
            started REAL NOT NULL, report TEXT NOT NULL);
    """)
    # Only the holder of the independent process lock can recover abandoned work.
    db.execute("""UPDATE attempts SET report=json_set(report,'$.outcome','interrupted')
                  WHERE json_extract(report,'$.outcome')='running'""")
    db.execute("""DELETE FROM attempts WHERE started < ? AND id NOT IN
                  (SELECT id FROM attempts ORDER BY id DESC LIMIT 20)""",
               (datetime.now(timezone.utc).timestamp() - 7 * 86400,))


class Maintenance:
    def __init__(self, policy: Policy, provider: OllamaProvider, governor: ResourceGovernor):
        self.policy = policy
        self.provider = provider
        self.governor = governor

    async def _allowed(self, cycle: Cycle, running: bool = False) -> bool:
        decision = await asyncio.to_thread(self.governor.evaluate, current_job_running=running)
        if decision.is_eligible and not decision.should_pause:
            return True
        cycle.state = "deferred"
        cycle.reasons = decision.reasons
        return False

    async def _run(self, topic: Topic, attempt: Attempt, cycle: Cycle) -> None:
        runner = ResearchMissionRunner(provider=self.provider)
        async with asyncio.timeout(self.policy.timeout_seconds):
            task = asyncio.create_task(runner.execute_mission(
                topic.goal, max_steps=self.policy.max_steps, refresh=True,
            ))
            try:
                while not task.done():
                    await asyncio.wait({task}, timeout=POLL_SECONDS)
                    if not await self._allowed(cycle, running=True):
                        attempt.outcome = "interrupted"
                        return
                result = task.result()
            finally:
                if not task.done():
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
        attempt.mission_id = result.mission_id
        if result.status != MissionStatus.COMPLETED:
            attempt.outcome = "failed"
            return
        # Only the atomic finalization is outside the inference deadline.
        saved = await save_verified(result, target_ids=frozenset(topic.ids))
        attempt.changes = result.changes or RefreshSummary()
        attempt.outcome = "completed" if saved else "no_change"

    async def _cycle(self, db: sqlite3.Connection, cycle: Cycle) -> None:
        if (not isinstance(self.provider, OllamaProvider) or not local_provider(self.provider)
                or self.provider.model_name.strip().casefold().endswith((":cloud", "-cloud"))):
            cycle.state = "provider_blocked"
            return
        queue = await plan(self.policy)
        cycle.due = len(queue)
        for topic in queue:
            if cycle.attempts >= self.policy.cycle_limit:
                break
            now = datetime.now(timezone.utc).timestamp()
            used = db.execute("SELECT count(*) FROM attempts WHERE started >= ?", (now - 86400,)).fetchone()[0]
            if used >= self.policy.daily_limit:
                cycle.state = "daily_limit"
                break
            if db.execute("SELECT 1 FROM attempts WHERE topic=? AND started >= ?",
                          (topic.key, now - self.policy.cooldown_hours * 3600)).fetchone():
                if not cycle.attempts:
                    cycle.state = "cooldown"
                continue
            if not await self._allowed(cycle):
                break
            attempt = Attempt(reason=topic.reason)
            key = db.execute("INSERT INTO attempts(topic,started,report) VALUES (?,?,?)",
                             (topic.key, attempt.started.timestamp(), attempt.model_dump_json())).lastrowid
            cycle.attempts += 1
            cycle.state = "running"
            _record(db, cycle)
            try:
                await self._run(topic, attempt, cycle)
            except TimeoutError:
                attempt.outcome = "timeout"
            except asyncio.CancelledError:
                attempt.outcome = "cancelled"
                raise
            except Exception:
                attempt.outcome = "failed"
            finally:
                db.execute("UPDATE attempts SET report=? WHERE id=?", (attempt.model_dump_json(), key))
            if cycle.state == "deferred":
                break
            cycle.state = "completed"

    async def cycle(self) -> Cycle:
        cycle = Cycle()
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        # The lock is released by SQLite even on process death. Separate autocommit
        # accounting makes attempts durable before any inference starts.
        with closing(sqlite3.connect(LOCK, timeout=0)) as lock:
            try:
                lock.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                    raise
                return Cycle(state="busy")
            with closing(sqlite3.connect(LEDGER, isolation_level=None)) as db:
                _initialize(db)
                try:
                    await self._cycle(db, cycle)
                except asyncio.CancelledError:
                    cycle.state = "cancelled"
                    raise
                except Exception:
                    cycle.state = "error"
                finally:
                    _record(db, cycle)
        return cycle

    async def watch(self) -> AsyncIterator[Cycle]:
        while True:
            try:
                result = await self.cycle()
            except (OSError, sqlite3.Error):
                result = Cycle(state="error")
            yield result
            await asyncio.sleep(self.policy.interval_minutes * 60)
