"""File-backed knowledge discovery with scripted providers only."""
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest

from nova.identity.manager import IdentityManager
from nova.memory.recall import recall
from nova.memory.refresh import history
from nova.model.ollama import OllamaProvider
from nova.model.schemas import GenerationResult
from nova.orchestrator.runner import NovaOrchestrator
from nova.scheduler.maintenance import Maintenance, Policy, plan, status
from nova.scheduler.discovery import gaps
from nova.scheduler.resource_manager import ResourceDecision, ResourceState
from nova.scraping.schemas import ScrapedDocument
from nova.search.live import LiveResearch
from nova.search.providers import SearchResult

QUESTION = "How many stations does Atlas have?"
FACT = "Atlas has 15 stations"
IDENTITY = str(Path(__file__).resolve().parents[2] / "config/identity.yaml")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def worker(questions=(QUESTION,), claim=FACT, **settings):
    model = OllamaProvider()
    model.generate = AsyncMock(return_value=GenerationResult(text=claim + " [1][2].", model_name="test"))
    governor = Mock()
    governor.evaluate.return_value = ResourceDecision(state=ResourceState.READY, is_eligible=True)
    return Maintenance(Policy(**settings), model, governor, questions=questions)


def result(site):
    return SearchResult(rank=1, url=f"https://{site}.org/stations", title="Article",
                        snippet="Not evidence", source_engine="duckduckgo")


def pages(claim=FACT):
    async def fetch(url):
        text = "Atlas has 10 stations" if "gamma" in url else claim
        return ScrapedDocument(url=url, status_code=200,
                               raw_content=f"<p>{text}.</p><p>Notes from {url.split('/')[2]}.</p>")
    return fetch


async def ask():
    provider = OllamaProvider()
    provider.generate = AsyncMock(return_value=GenerationResult(text="private assistant text", model_name="test"))
    runner = NovaOrchestrator(provider=provider, identity_manager=IdentityManager(config_path=IDENTITY))
    try:
        for _ in range(2):
            await runner.process_query(QUESTION)
        await runner.process_query("What is my secret?", use_memory=False)
        await runner.process_query("Hello")
    finally:
        await runner.shutdown()


@pytest.mark.asyncio
async def test_discovery_requires_permission_then_closes_gap_after_restart():
    await ask()
    suggestions = await gaps()
    assert [(s.question, s.count) for s in suggestions] == [(QUESTION, 2)]
    with patch.object(LiveResearch, "search", side_effect=[[result("alpha"), result("beta")], []]) as search, \
            patch.object(LiveResearch, "fetch", side_effect=pages()) as fetch:
        assert (await worker(questions=()).cycle()).attempts == 0
        queue = await plan(Policy(), (QUESTION, QUESTION))
        assert len(queue) == 1 and queue[0].reason == "gap"
        search.assert_not_called()
        assert (await worker().cycle()).attempts == 1
        assert [c.args[0] for c in search.await_args_list] == [QUESTION, QUESTION + " conflicting evidence"]
        assert fetch.await_count == 2
        assert await gaps() == []
        assert (await worker().cycle()).due == 0
    assert (await recall(QUESTION)).items[0].claim == FACT
    assert (await history(1))[0]["decision"] == "discovered"
    attempt = status().recent[0]
    assert attempt.online and attempt.discovered == 1 and attempt.queries == 2 and attempt.pages == 2
    assert "Atlas" not in status().model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["conflict", "one_source", "unrelated", "failure"])
async def test_no_promotion_on_inadequate_support(case):
    claim = "Elsewhere has 20 stations" if case == "unrelated" else FACT
    first = [result("alpha")] if case == "one_source" else [result("alpha"), result("beta")]
    second = [result("gamma")] if case == "conflict" else []
    with patch.object(LiveResearch, "search", side_effect=OSError("private") if case == "failure" else [first, second]), \
            patch.object(LiveResearch, "fetch", side_effect=pages(claim)):
        await worker(claim=claim).cycle()
    assert not (await recall(QUESTION)).items and not await history(10)
    assert status().recent[0].discovered == 0
    assert "private" not in status().model_dump_json()


@pytest.mark.asyncio
async def test_web_limits_survive_restart():
    questions = (QUESTION, "What are the moons of Mars?")
    with patch.object(LiveResearch, "search", return_value=[result("alpha"), result("beta")]) as search, \
            patch.object(LiveResearch, "fetch", side_effect=pages()) as fetch:
        for _ in range(2):
            await worker(questions, online_daily_limit=1, query_limit=1, page_limit=2).cycle()
        assert search.await_count == 1 and fetch.await_count == 2
        assert len(status().recent) == 1
    assert not await history(1)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["alias", "failure", "timeout", "cap"])
async def test_countercheck_required_before_publication(case, monkeypatch):
    question = "How many moons does Jupiter have?"
    claim = "Jupiter has 12 moons"
    monkeypatch.setattr("nova.search.live.NETWORK_SECONDS", 0.5)

    async def fetch(url):
        if "gamma" in url:
            if case == "failure":
                raise OSError("offline")
            if case == "timeout":
                await asyncio.sleep(5)
            return ScrapedDocument(url=url, status_code=200,
                                   raw_content="<p>Jupiter has 15 natural satellites.</p>")
        return await pages(claim)(url)

    with patch.object(LiveResearch, "search", side_effect=[[result("alpha"), result("beta")], [result("gamma")]]), \
            patch.object(LiveResearch, "fetch", side_effect=fetch):
        await worker((question,), claim, page_limit=2 if case == "cap" else 4).cycle()
    attempt = status().recent[0]
    assert attempt.queries == (1 if case == "cap" else 2)
    assert attempt.outcome == ("failed" if case in {"failure", "timeout"} else "no_change")
    assert not await history(1)


@pytest.mark.asyncio
async def test_fallback_after_empty_search_cannot_publish():
    with patch.object(LiveResearch, "search", side_effect=[[], [result("alpha"), result("beta")]]) as search, \
            patch.object(LiveResearch, "fetch", side_effect=pages()):
        await worker().cycle()
    assert [call.args[0] for call in search.await_args_list] == [QUESTION, QUESTION + " independent sources"]
    assert status().recent[0].outcome == "no_change"
    assert not await history(1)


@pytest.mark.asyncio
async def test_cli_preview_and_invalid_permission(capsys):
    from nova.cli.main import build_parser
    from nova.cli.maintenance import run_maintenance

    config = str(Path(IDENTITY).with_name("scheduler.yaml"))
    args = build_parser().parse_args(["maintenance", "plan", "--config", config, "--research", QUESTION])
    with patch.object(LiveResearch, "search") as search:
        assert await run_maintenance(args) == 0
        assert QUESTION in capsys.readouterr().out
        assert not Path("data").exists()
        args.research = ["private\nquestion"]
        assert await run_maintenance(args) == 1
        assert "private" not in capsys.readouterr().err
        search.assert_not_called()


@pytest.mark.asyncio
async def test_activity_interrupts_network_and_charges_attempt(monkeypatch):
    monkeypatch.setattr("nova.scheduler.maintenance.POLL_SECONDS", 0.02)
    scheduler = worker()
    started = asyncio.Event()

    async def stall(query):
        started.set()
        await asyncio.sleep(10)

    scheduler.governor.evaluate.side_effect = lambda **kw: ResourceDecision(
        state=ResourceState.READY, is_eligible=not started.is_set())
    with patch.object(LiveResearch, "search", side_effect=stall):
        await scheduler.cycle()
    assert status().recent[0].outcome == "interrupted"
    assert (await worker().cycle()).attempts == 0
    assert not await history(1)
