"""Actual ingestion, Ollama adapter with offline transport, API, CLI, memory and curation."""

import argparse
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import pytest_asyncio

from scripts.curate_dataset import curate_from_db
from nova.agent.orchestrator import NovaAgent
from nova.api import routes
from nova.api.schemas import MissionLaunchRequest
from nova.cli.main import run_mission_command
from nova.identity.manager import IdentityManager
from nova.memory.models import MemoryItemCreate
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.model.mock import MockProvider
from nova.model.ollama import OllamaProvider
from nova.orchestrator.mission import MissionStatus, ResearchMissionRunner
from nova.scraping.pipeline import WebIngestionPipeline
from nova.scraping.schemas import ScrapedDocument
from nova.training.candidate_collector import CandidateCollector
from nova.training.quality_gate import QualityGate

FACT = "Saturn has a ring system made of ice and rock"
CITED = FACT + " [1] [2]."
MIXED = CITED + "\nSaturn has green cities [1][99]."
GOAL = "Describe the ring system of Saturn from local observations"
DB = "sqlite+aiosqlite:///data/memory/nova_memory.db"


@pytest_asyncio.fixture
async def corpus(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pipeline = WebIngestionPipeline()
    for name, note in [("alpha", "Telescope observations."), ("beta", "Astronomy reference.")]:
        result = await pipeline.ingest_scraped_document(ScrapedDocument(
            url=f"https://{name}.org/rings", status_code=200, content_type="text/markdown",
            raw_content=f"{FACT}. {note} Saturn is visible.",
        ))
        assert result.chunks_count == 1, result
    monkeypatch.setattr(routes, "_ACTIVE_MISSIONS", {})


@pytest_asyncio.fixture
async def provider():
    def respond(request):
        assert request.url.path == "/api/generate"
        return httpx.Response(200, json={"response": MIXED, "done": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond), base_url="http://localhost") as client:
        yield OllamaProvider(client=client, max_retries=1)


@pytest_asyncio.fixture
async def memory(corpus):
    store = SQLiteMemoryStore(db_url=DB)
    await store.initialize()
    try:
        yield store
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_persist_only_verified_and_recheck_on_curation(provider, memory):
    collector = CandidateCollector()
    runner = ResearchMissionRunner(provider=provider, memory_store=memory, candidate_collector=collector)
    result = await runner.execute_mission(GOAL, max_steps=1)
    assert result.status == MissionStatus.COMPLETED
    assert result.confidence_score == 0.5
    assert result.to_dict()["verification"]["status"] == "partial"
    assert "green cities" not in result.synthesis_report
    rows = await memory.query(source_type="verified_research")
    assert [row.content for row in rows] == [FACT]
    assert len(await memory.get_pending_outbox_items()) == 1
    assert result.training_samples_created == 1
    sample, = collector.list_samples()
    assert sample.target_text == FACT
    assert collector.verified_research(rows[0]).target_text == FACT
    assert {r.uri for r in sample.evidence} == set(result.sources)
    assert QualityGate().evaluate(sample).passed
    relaxed = QualityGate(strict_factuality=False, strict_provenance=False, min_quality_score=0)
    altered = "Saturn has no rings"
    forged = [ref.model_copy(update={"snippet": altered}) for ref in sample.evidence]
    exposed = sample.evidence[0].model_copy(update={"uri": "https://alpha.org/person@example.org"})
    unsafe = sample.model_copy(update={"evidence": [exposed, sample.evidence[1]]})
    assert any(code.value == "PII_DETECTED" for code in relaxed.evaluate(unsafe).rejection_reasons)
    for changes in [
        {"target_text": altered, "evidence": forged}, {"input_text": "different query"},
        {"target_text": "Unsupported target"}, {"evidence": sample.evidence[:1]},
        {"evidence": [sample.evidence[0]] * 2}, {"is_synthetic": True},
        {"verification_state": "UNKNOWN"}, {"evidence": []},
    ]:
        assert not relaxed.evaluate(sample.model_copy(update=changes)).passed


@pytest.mark.asyncio
@pytest.mark.parametrize("revision", [CITED, "Saturn is not visible [1][2]."])
async def test_dispute_retried_once_and_rechecked(provider, memory, revision):
    outputs = iter(["notes", "Saturn is not visible [1][2].", revision])
    prompts = []

    async def generate(prompt):
        prompts.append(prompt)
        return next(outputs)

    runner = ResearchMissionRunner(provider=provider, memory_store=memory)
    result = await runner.execute_mission(GOAL, max_steps=1, generate=generate)
    assert result.status == MissionStatus.COMPLETED
    assert len(prompts) == 3 and "Revise the answer" in prompts[-1]
    assert result.verification.prior_conflicts[0].conflicts[0].quote == "Saturn is visible."
    assert result.confidence_score == int(revision == CITED)
    assert len(await memory.query()) == int(revision == CITED)


@pytest.mark.asyncio
async def test_mock_cannot_learn_even_with_exact_citations(memory):
    runner = ResearchMissionRunner(provider=MockProvider(default_response=CITED), memory_store=memory,
                                   candidate_collector=CandidateCollector())
    result = await runner.execute_mission(GOAL, max_steps=1)
    assert result.verification.status == "simulated"
    assert result.training_samples_created == 0 and not await memory.query()


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [True, False])
async def test_api_delivery_and_memory(provider, memory, fail):
    with patch.object(routes, "_write_report", wraps=routes._write_report,
                      side_effect=PermissionError if fail else None):
        identity = IdentityManager(config_path=str(Path(__file__).resolve().parents[2] / "config/identity.yaml"))
        launch = await routes.launch_mission(MissionLaunchRequest(goal=GOAL, max_steps=1), NovaAgent(provider, identity))
        await routes._ACTIVE_MISSIONS[launch.mission_id]["task"]
    detail = await routes.get_mission_detail(launch.mission_id)
    if fail:
        assert detail.status == "FAILED" and not await memory.query()
        return
    assert detail.status == "COMPLETED" and detail.memories_saved == 1
    assert "green cities" not in detail.summary
    assert detail.model_dump(mode="json")["verification"]["coverage"] == 0.5
    body = Path(detail.artifacts[0]).read_text(encoding="utf-8")
    assert "UNKNOWN" in body and "Support [1]" in body and "https://alpha.org" in body
    assert [row.content for row in await memory.query()] == [FACT]


@pytest.mark.asyncio
async def test_cli_delivery_and_memory(provider, memory, capsys):
    with patch("nova.cli.main.resolve_model_provider", return_value=provider):
        code = await run_mission_command(argparse.Namespace(goal=GOAL, max_steps=1))
    output = capsys.readouterr().out
    assert code == 0 and "1/2 claims verified" in output and "UNKNOWN" in output
    assert "Verified memories saved: 1" in output
    assert [row.content for row in await memory.query()] == [FACT]


@pytest.mark.asyncio
async def test_dataset_export_cannot_bypass_verification(provider, memory, tmp_path):
    result = await ResearchMissionRunner(provider=provider, memory_store=memory).execute_mission(GOAL, max_steps=1)
    item, = await memory.query()
    altered = item.provenance.copy()
    altered["query"] = "Altered query that has no valid lineage"
    await memory.create_many([
        MemoryItemCreate(content="Unverified research draft: claims without any evidence."),
        MemoryItemCreate(content="Unsupported research findings classified as research.", source_type="research"),
        MemoryItemCreate(content=FACT, source_type="verified_research", source_id=result.mission_id, provenance=altered),
    ])
    path = tmp_path / "curated.json"
    assert await curate_from_db(Path("data/memory/nova_memory.db"), path, 0) == 0
    sample, = json.loads(path.read_text())["samples"]
    assert sample["completion"] == FACT + "<|im_end|>" and GOAL in sample["prompt"]


@pytest.mark.asyncio
async def test_api_waits_for_final_memory_result(provider, memory):
    started, release = asyncio.Event(), asyncio.Event()

    async def blocked_save(result):
        started.set()
        await release.wait()
        raise OSError("storage error")

    identity = IdentityManager(config_path=str(Path(__file__).resolve().parents[2] / "config/identity.yaml"))
    with patch.object(routes, "save_verified", new=blocked_save):
        launch = await routes.launch_mission(MissionLaunchRequest(goal=GOAL, max_steps=1), NovaAgent(provider, identity))
        task = routes._ACTIVE_MISSIONS[launch.mission_id]["task"]
        try:
            await asyncio.wait_for(started.wait(), 5)
            assert (await routes.get_mission_detail(launch.mission_id)).status == "FINALIZING"
        finally:
            release.set()
            await task
    detail = await routes.get_mission_detail(launch.mission_id)
    assert detail.status == "COMPLETED" and "could not be saved" in detail.summary
    assert "storage error" not in detail.summary
