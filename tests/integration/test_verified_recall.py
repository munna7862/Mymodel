"""Mission-to-chat integration with isolated, real SQLite files and scripted inference."""

import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from nova.identity.manager import IdentityManager
from nova.learning.research import verify
from nova.memory.models import MemoryItemCreate, MemoryStatus
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.model.ollama import OllamaProvider
from nova.model.schemas import GenerationResult
from nova.orchestrator.mission import MissionResult, MissionStatus, verified_memories
from nova.orchestrator.runner import NovaOrchestrator

DB = Path("data/memory/nova_memory.db")
FACT = "Saturn has rings made of ice and rock"
QUESTION = "What are Saturn's rings made of?"
IDENTITY = str(Path(__file__).resolve().parents[2] / "config/identity.yaml")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def item(claim=FACT, days=1, mission="mission-a"):
    when = datetime.now(timezone.utc) - timedelta(days=days)
    hits = [
        dict(url=f"https://{site}.org/facts", excerpt=f"{claim}. Notes from {site}.",
             chunk_id=site, source_type="web_page", content_hash=hashlib.sha256((site + claim).encode()).hexdigest(),
             fetched_at=when.isoformat(), created_at=when.isoformat(), risk_score="0.0")
        for site in ("alpha", "beta")
    ]
    report = verify(f"{claim} [1][2].", hits, now=when, simulated=False)
    result = MissionResult(mission_id=mission, goal="private mission query", status=MissionStatus.COMPLETED,
                           synthesis_report=report.answer(), verification=report)
    record, = verified_memories(result)
    return record


async def save(*items):
    store = SQLiteMemoryStore(f"sqlite+aiosqlite:///{DB}")
    try:
        await store.initialize()
        await store.create_many(items)
    finally:
        await store.close()


def provider():
    model = OllamaProvider()
    model.generate = AsyncMock(return_value=GenerationResult(text="Scripted response", model_name="offline"))
    return model


@pytest.mark.asyncio
async def test_cli_reopens_store_without_promoting_transcripts():
    await save(item(), MemoryItemCreate(content="User: Saturn\nNova: unrelated secret"),
               item("Jupiter has several large moons"))
    model = provider()
    runner = NovaOrchestrator(provider=model, identity_manager=IdentityManager(config_path=IDENTITY))
    try:
        response = await runner.process_query(QUESTION)
        prompt = model.generate.await_args.args[0].prompt
        assert FACT in prompt and "unrelated secret" not in prompt and "Jupiter" not in prompt
        assert "private mission query" not in prompt
        assert response["recall"]["items"][0]["sources"][0]["url"] == "https://alpha.org/facts"
        assert response["memory_context"] == [FACT]
    finally:
        await runner.shutdown()


@pytest.mark.asyncio
async def test_stale_record_then_refresh_without_restart():
    from nova.memory.recall import recall

    await save(item(days=366))
    old = await recall(QUESTION)
    assert not old.items and "expired" in old.refresh_reasons
    assert FACT not in old.augment(QUESTION)
    await save(item(mission="new"))
    current = await recall(QUESTION)
    assert [m.claim for m in current.items] == [FACT] and not current.refresh_reasons


@pytest.mark.asyncio
async def test_conflicts_are_withheld():
    from nova.memory.recall import recall

    await save(item(), item("Saturn does not have rings made of ice and rock", mission="other"))
    report = await recall(QUESTION)
    assert not report.items and "conflict" in report.refresh_reasons
    assert "refresh" in report.augment(QUESTION).lower()


@pytest.mark.asyncio
async def test_tampered_or_retired_sources_never_reach_context():
    from nova.memory.recall import recall

    tampered = item()
    tampered.provenance["lineage"] = "changed"
    await save(tampered, item().model_copy(update={"status": MemoryStatus.SUPERSEDED}),
               item().model_copy(update={"status": MemoryStatus.ARCHIVED}))
    report = await recall(QUESTION)
    assert not report.items
    assert FACT not in report.augment(QUESTION)


@pytest.mark.asyncio
async def test_changed_local_document_fails_closed():
    from nova.memory.recall import recall

    await save(item())
    with sqlite3.connect(DB) as conn:
        conn.executescript("""
            CREATE TABLE scraped_documents(url TEXT, status TEXT, content_hash TEXT, fetched_at TEXT, risk_score REAL);
            INSERT INTO scraped_documents VALUES ('https://alpha.org/facts','completed','changed','2099-01-01T00:00:00+00:00',0);
        """)
    conn.close()
    report = await recall(QUESTION)
    assert not report.items and "source changed" in report.refresh_reasons


@pytest.mark.asyncio
async def test_relevance_history_and_no_match():
    from nova.memory.recall import recall

    await save(item(), item(days=2, mission="older"), item("Jupiter has many natural satellites"))
    assert not (await recall("Hello!")).items
    assert not (await recall("Explain Python decorators", previous_user=QUESTION)).items
    followup = await recall("What are they made of?", previous_user="Tell me about Saturn rings")
    assert [x.claim for x in followup.items] == [FACT]
    assert followup.items[0].mission_id == "mission-a"
    assert not (await recall(QUESTION, enabled=False)).items
