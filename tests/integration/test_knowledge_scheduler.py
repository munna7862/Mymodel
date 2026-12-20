"""Maintenance acceptance using temporary verified records and scripted inference."""
import asyncio
import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from nova.api.app import create_app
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


async def seed(topic="Atlas", days=60, count=12, *, refresh=False, goal=None, claim=None):
    claim = claim or f"{topic} has {count} stations"
    when = datetime.now(timezone.utc) - timedelta(days=days)
    hits = [dict(url=f"https://{topic.lower()}{site}.org/stations", excerpt=f"{claim}. Notes from {site}.",
                 chunk_id=site, source_type="web_page", content_hash=hashlib.sha256((site + claim).encode()).hexdigest(),
                 fetched_at=when.isoformat(), created_at=when.isoformat(), risk_score="0.0")
            for site in ("alpha", "beta")]
    report = verify(f"{claim} [1][2].", hits, simulated=False, now=when)
    result = MissionResult(f"{topic}-{days}", goal or f"{topic} stations", MissionStatus.COMPLETED,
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


@pytest.mark.asyncio
async def test_periodic_watch_rescans_and_stops(monkeypatch):
    scheduler = worker(interval_minutes=2, cycle_limit=1)
    schedule = scheduler.watch()
    assert (await anext(schedule)).state == "idle"
    await seed()
    await seed("Beta")
    pause = AsyncMock()
    from nova.scheduler import maintenance
    with monkeypatch.context() as ctx:
        ctx.setattr(maintenance.asyncio, "sleep", pause)
        second = await anext(schedule)
    assert second.due == 2 and second.attempts == 1
    assert pause.await_args_list[0].args == (120,)
    await schedule.aclose()
    assert (await worker().cycle()).attempts == 1


@pytest.mark.asyncio
async def test_interruption_before_commit_and_timeout(monkeypatch):
    await seed()
    scheduler = worker()
    monkeypatch.setattr("nova.scheduler.maintenance.POLL_SECONDS", 0.01)
    scheduler.governor.evaluate.side_effect = [
        ResourceDecision(state=ResourceState.READY, is_eligible=True),
        ResourceDecision(state=ResourceState.BLOCKED, is_eligible=False, should_pause=True,
                         reasons=["GPU_TEMPERATURE_EXCEEDED"]),
    ]

    async def stall(*args, **kwargs):
        await asyncio.Event().wait()

    scheduler.provider.generate.side_effect = stall
    assert (await scheduler.cycle()).state == "deferred"
    assert status().recent[0].outcome == "interrupted"
    await seed("Other")
    other = worker(timeout_seconds=1)
    other.provider.generate.side_effect = stall
    await asyncio.wait_for(other.cycle(), 5)
    assert status().recent[0].outcome == "timeout"
    assert not await history(10)


@pytest.mark.asyncio
async def test_priority_disputes_expiration_and_simulation():
    await seed("Ancient", 370)
    await seed("Dispute", 2)
    await seed("Dispute", 1, 19)
    await seed("Simulated")
    with sqlite3.connect(DATABASE) as db:
        db.execute("UPDATE memories SET is_simulation=1 WHERE source_id='Simulated-60'")
    db.close()
    assert [job.reason for job in await plan(Policy())] == ["dispute", "expired"]


@pytest.mark.asyncio
async def test_failure_and_crash_recovery():
    from nova.scheduler.maintenance import LEDGER

    await seed()
    scheduler = worker()
    scheduler.provider.generate.side_effect = RuntimeError("private diagnostic")
    await scheduler.cycle()
    assert status().recent[0].outcome == "failed"
    assert "diagnostic" not in status().model_dump_json()
    with sqlite3.connect(LEDGER) as db:
        db.execute("UPDATE attempts SET report=json_set(report, '$.outcome','running')")
    db.close()
    assert (await worker().cycle()).state == "cooldown"
    assert status().recent[0].outcome == "interrupted"


@pytest.mark.asyncio
async def test_report_local_only():
    import httpx
    from nova.model.mock import MockProvider

    await seed()
    await worker().cycle()
    app = create_app(provider=MockProvider(), identity_path=str(Path(__file__).resolve().parents[2] / "config/identity.yaml"))
    for host, origin, code in [("127.0.0.1", "http://localhost", 200),
                               ("127.0.0.1", "https://elsewhere.example", 403),
                               ("10.1.1.1", "http://localhost", 403)]:
        transport = httpx.ASGITransport(app=app, client=(host, 8000))
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as api:
            r = await api.get("/api/v1/maintenance", headers={"Origin": origin})
            assert r.status_code == code and "Atlas" not in r.text
            if code == 200:
                assert r.json()["last"]["attempts"] == 1
    await app.state.agent.close()


@pytest.mark.asyncio
async def test_cli_local_transport_and_config(monkeypatch, capsys):
    import httpx
    from nova.cli.main import build_parser
    from nova.cli.maintenance import run_maintenance
    from nova.scheduler.resource_manager import ResourceGovernor

    await seed()
    path = Path("schedule.yml")
    path.write_text("knowledge_maintenance: {cycle_limit: 0}", encoding="utf-8")
    args = build_parser().parse_args(["maintenance", "run", "--config", str(path)])
    assert await run_maintenance(args) == 1
    path.write_text("knowledge_maintenance: {max_steps: 1}", encoding="utf-8")
    args.action = "plan"
    assert await run_maintenance(args) == 0 and "Atlas stations" in capsys.readouterr().out
    assert status().last is None
    requests = []

    async def respond(self, method, url, **kwargs):
        requests.append((method, url))
        return httpx.Response(200, json={"response": "No evidence."})

    monkeypatch.setattr(httpx.AsyncClient, "request", respond)
    monkeypatch.setattr(ResourceGovernor, "evaluate", worker().governor.evaluate)
    args.action = "run"
    assert await run_maintenance(args) == 0
    assert requests == [("POST", "http://127.0.0.1:11434/api/generate")] * 2
    args.action = "status"
    assert await run_maintenance(args) == 0
    assert "no_change" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_young_conflicts_and_aliases_across_goals():
    await seed("Atlas", 2)
    await seed("Atlas", 1, 15)
    await seed("Jupiter", 2, claim="Jupiter has 12 moons", goal="Jupiter moons")
    await seed("Jupiter", 1, claim="Jupiter has 15 natural satellites", goal="Jupiter natural satellites")
    with sqlite3.connect(DATABASE) as db:
        db.execute("UPDATE memories SET importance=0.95 WHERE source_id='Atlas-2'")
    db.close()
    queue = await plan(Policy())
    assert len(queue) == 3 and all(job.reason == "dispute" for job in queue)
    assert queue[0].importance == 0.95 and len(queue[0].ids) == 2


@pytest.mark.asyncio
async def test_unsafe_evidence_and_cloud_guard():
    import json

    await seed()
    with sqlite3.connect(DATABASE) as db:
        data = json.loads(db.execute("SELECT provenance FROM memories").fetchone()[0])
        ref = data["evidence"][0]
        ref["uri"] += "\x1b[0m"
        ref["metadata"]["url"] = ref["uri"]
        db.execute("UPDATE memories SET provenance=?", (json.dumps(data),))
    db.close()
    assert await plan(Policy()) == []
    scheduler = worker()
    scheduler.provider.set_model_name("test:cloud")
    assert (await scheduler.cycle()).state == "provider_blocked"
    assert not status().recent


@pytest.mark.asyncio
async def test_invalid_database_has_sanitized_preview(capsys):
    from nova.cli.main import build_parser
    from nova.cli.maintenance import run_maintenance

    DATABASE.parent.mkdir(parents=True)
    DATABASE.write_bytes(b"not a SQLite database")
    config = Path("policy.yaml")
    config.write_text("{}", encoding="utf-8")
    args = build_parser().parse_args(["maintenance", "plan", "--config", str(config)])
    assert await run_maintenance(args) == 1
    assert "Maintenance unavailable" in capsys.readouterr().err


@pytest.mark.asyncio
async def test_scheduled_persistence_cannot_change_an_unselected_topic():
    await seed("Atlas")
    await seed("Delta", 2)
    selected, = await plan(Policy())
    hits = await seed("Temporary", 1, claim="Delta has 15 stations")
    # Remove the fixture row so the existing Delta group is the only matching target.
    with sqlite3.connect(DATABASE) as db:
        db.execute("UPDATE memories SET status='ARCHIVED' WHERE source_id='Temporary-1'")
    db.close()
    report = verify("Delta has 15 stations [1][2].", hits, simulated=False)
    result = MissionResult("refresh", selected.goal, MissionStatus.COMPLETED,
                           report.answer(), verification=report, refresh=True)
    assert await save_verified(result, target_ids=frozenset(selected.ids)) == 0
    assert result.changes.skipped == 1
    assert [m.claim for m in (await recall("Delta stations")).items] == ["Delta has 12 stations"]


@pytest.mark.asyncio
async def test_budget_opens_after_rolling_day_and_resource_recovery():
    from nova.scheduler.maintenance import LEDGER
    from nova.scheduler.resource_manager import HardwareSnapshot, ResourceGovernor

    await seed()
    scheduler = worker(daily_limit=1)
    governor = ResourceGovernor.from_yaml(Path(__file__).resolve().parents[2] / "config/scheduler.yaml")
    governor.idle_detector.get_inactivity_seconds = Mock(return_value=7200)
    governor.telemetry.collect = Mock(return_value=HardwareSnapshot(ac_connected=False))
    scheduler.governor = governor
    assert (await scheduler.cycle()).state == "deferred"
    assert "AC_POWER_DISCONNECTED" in status().last.reasons
    governor.telemetry.collect.return_value = HardwareSnapshot(ac_connected=True)
    assert (await scheduler.cycle()).attempts == 1
    with sqlite3.connect(LEDGER) as db:
        db.execute("UPDATE attempts SET started=started-86401")
    db.close()
    assert (await scheduler.cycle()).attempts == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("failed_page", [False, True])
async def test_authorized_online_refresh_uses_operator_spelling(failed_page):
    from unittest.mock import patch
    from nova.scraping.schemas import ScrapedDocument
    from nova.search.live import LiveResearch
    from nova.search.providers import SearchResult

    await seed(goal="ATLAS  stations")
    approved = "Atlas stations"
    scheduler = worker()
    scheduler.provider.generate.return_value = GenerationResult(text="Atlas has 15 stations [1][2].", model_name="test")
    public = Maintenance(Policy(), scheduler.provider, scheduler.governor, questions=(approved,))
    hits = [SearchResult(rank=1, url=f"https://{site}.org/stations", title="Data", snippet="",
                         source_engine="duckduckgo") for site in ("atlasalpha", "atlasbeta", "third")]

    async def fetch(url):
        if "third" in url:
            raise OSError("unavailable")
        return ScrapedDocument(url=url, status_code=200,
                               raw_content=f"<p>Atlas has 15 stations.</p><p>Source {url.split('/')[2]}.</p>")

    assert not (await plan(Policy()))[0].online
    with patch.object(LiveResearch, "search", side_effect=[hits[:2], hits[2:] if failed_page else []]) as search, \
            patch.object(LiveResearch, "fetch", side_effect=fetch):
        await public.cycle()
    assert [call.args[0] for call in search.await_args_list] == [approved, approved + " conflicting evidence"]
    assert status().recent[0].outcome == ("failed" if failed_page else "completed")
    assert (await recall(approved)).items[0].claim == ("Atlas has 12 stations" if failed_page else "Atlas has 15 stations")
