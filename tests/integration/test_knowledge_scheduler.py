"""Maintenance acceptance using temporary verified records and scripted inference."""
import asyncio
import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from nova.learning.research import verify
from nova.memory.recall import DATABASE, recall
from nova.memory.refresh import history
from nova.model.ollama import OllamaProvider
from nova.model.schemas import GenerationResult
from nova.orchestrator.mission import MissionResult, MissionStatus, save_verified
from nova.scheduler.maintenance import Maintenance, Policy, plan, status
from nova.scheduler.resource_manager import ResourceDecision, ResourceState


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


async def seed(topic="Atlas", days=60, count=12, *, refresh=False):
    claim = f"{topic} has {count} stations"
    when = datetime.now(timezone.utc) - timedelta(days=days)
    hits = [dict(url=f"https://{topic.lower()}{site}.org/stations", excerpt=f"{claim}. Notes from {site}.",
                 chunk_id=site, source_type="web_page", content_hash=hashlib.sha256((site + claim).encode()).hexdigest(),
                 fetched_at=when.isoformat(), created_at=when.isoformat(), risk_score="0.0")
            for site in ("alpha", "beta")]
    report = verify(f"{claim} [1][2].", hits, simulated=False, now=when)
    result = MissionResult(f"{topic}-{days}", f"{topic} stations", MissionStatus.COMPLETED,
                           report.answer(), verification=report, refresh=refresh)
    assert await save_verified(result) == 1
    return hits


def worker(**settings):
    model = OllamaProvider()
    model.generate = AsyncMock(return_value=GenerationResult(text="No supporting evidence.", model_name="local"))
    governor = Mock()
    governor.evaluate.return_value = ResourceDecision(state=ResourceState.READY, is_eligible=True)
    return Maintenance(Policy(**settings), model, governor)


@pytest.mark.asyncio
async def test_plan_is_read_only_and_ranks_verified_topics():
    assert await plan(Policy()) == [] and not DATABASE.exists()
    await seed()
    await seed(days=65)
    await seed("Delta", 45)
    await seed("Young", 2)
    await seed("Bogus")
    with sqlite3.connect(DATABASE) as db:
        db.execute("UPDATE memories SET importance=0.9 WHERE source_id='Delta-45'")
        db.execute("UPDATE memories SET content='Invalid evidence' WHERE source_id='Bogus-60'")
    db.close()
    queue = await plan(Policy())
    assert [job.goal for job in queue] == ["Delta stations", "Atlas stations"]
    assert queue[1].age_days == 65
    assert not await plan(Policy(age_days=90))


@pytest.mark.asyncio
async def test_governor_and_daily_cap_survive_restart():
    await seed()
    await seed("Delta")
    scheduler = worker()
    scheduler.governor.evaluate.return_value = ResourceDecision(
        state=ResourceState.ACTIVE, is_eligible=False, reasons=["USER_ACTIVE"])
    assert (await scheduler.cycle()).state == "deferred"
    scheduler.provider.generate.assert_not_awaited()
    assert (await worker(daily_limit=1).cycle()).attempts == 1
    assert (await worker(daily_limit=1).cycle()).state == "daily_limit"
    assert len(status().recent) == 1


@pytest.mark.asyncio
async def test_real_correction_and_report_after_restart():
    from nova.scraping.pipeline import WebIngestionPipeline
    from nova.scraping.schemas import ScrapedDocument

    hits = await seed()
    pipeline = WebIngestionPipeline()
    for hit in hits:
        doc = ScrapedDocument(url=hit["url"], status_code=200,
                              raw_content=f"<p>{hit['excerpt'].replace('12', '15')}</p>")
        assert (await pipeline.ingest_scraped_document(doc)).chunks_count == 1
    scheduler = worker(max_steps=1)
    scheduler.provider.generate.return_value = GenerationResult(text="Atlas has 15 stations [1][2].", model_name="local")
    assert (await plan(Policy()))[0].reason == "changed"
    assert (await scheduler.cycle()).attempts == 1
    assert scheduler.provider.generate.await_count == 2
    assert status().recent[0].changes.corrected == 1
    assert "Atlas" not in status().model_dump_json()
    assert (await history(1))[0]["decision"] == "corrected"
    assert (await recall("Atlas stations")).items[0].claim == "Atlas has 15 stations"
    assert await plan(Policy()) == []


@pytest.mark.asyncio
async def test_overlap_cancel_and_cooldown():
    await seed()
    scheduler = worker()
    entered = asyncio.Event()

    async def stall(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    scheduler.provider.generate.side_effect = stall
    task = asyncio.create_task(scheduler.cycle())
    await asyncio.wait_for(entered.wait(), 5)
    try:
        assert (await worker().cycle()).state == "busy"
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert status().recent[0].outcome == "cancelled"
    assert (await worker().cycle()).state == "cooldown"


@pytest.mark.asyncio
async def test_remote_provider_never_runs():
    await seed()
    scheduler = worker()
    scheduler.provider.base_url = "https://remote.example"
    assert (await scheduler.cycle()).state == "provider_blocked"
    scheduler.provider.generate.assert_not_awaited()
