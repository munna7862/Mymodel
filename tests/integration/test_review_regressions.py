"""Regression cases from the NOVA engineering review at 0d70ed6."""

import asyncio
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from nova.agent.snapshot_manager import WorkspaceSnapshotManager
from nova.api import routes
from nova.api.schemas import MissionLaunchRequest
from nova.cli.main import main
from nova.memory.backup import MemoryBackupManager
from nova.model.mock import MockProvider
from nova.orchestrator.mission import ResearchMissionRunner


@pytest.mark.parametrize(
    "existing, scope",
    [(".github/workflows/test.yml", None), ("notes.txt", ["src"])],
)
def test_rollback_preserves_untouched_files(tmp_path, existing, scope):
    (tmp_path / "src").mkdir()
    original = tmp_path / existing
    original.parent.mkdir(parents=True, exist_ok=True)
    original.write_text("original", encoding="utf-8")
    manager = WorkspaceSnapshotManager(workspace_root=tmp_path)
    before = manager.capture_snapshot(subdirectories=scope)
    manager.rollback(before)
    assert original.is_file(), f"Rollback removed {existing} without any edits"
    assert original.read_text(encoding="utf-8") == "original"


def test_restore_retains_live_database_if_final_rename_fails(tmp_path):
    db = tmp_path / "memory.db"
    conn = sqlite3.connect(db)
    try:
        conn.execute("CREATE TABLE notes (body TEXT)")
        conn.commit()
        backup = MemoryBackupManager.create_backup(db, tmp_path / "backups")
        conn.execute("INSERT INTO notes VALUES ('newer data')")
        conn.commit()
    finally:
        conn.close()
    original = db.read_bytes()
    with patch.object(Path, "rename", side_effect=OSError("rename unavailable")), \
         patch("os.replace", side_effect=OSError("replace unavailable")):
        with pytest.raises(OSError):
            MemoryBackupManager.restore_backup(backup, db)
    assert db.is_file(), "Failed restore removed the live database"
    assert db.read_bytes() == original


def test_serve_uses_the_resolved_provider():
    selected = MockProvider(model_name="selected-provider")
    with patch("nova.cli.main.resolve_model_provider", return_value=selected), \
         patch("uvicorn.run") as run:
        main(["serve"])
    assert run.call_args.args[0].state.agent.provider is selected


@pytest.mark.asyncio
async def test_ungrounded_mission_does_not_claim_high_confidence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = ResearchMissionRunner(provider=MockProvider(default_response="I don't know."))
    result = await runner.execute_mission("Check an unsupported claim")
    assert not result.sources
    assert not result.confidence_score


@pytest.fixture
def mission_tasks(monkeypatch, tmp_path):
    """Track only the tasks launched by the mission endpoints."""
    monkeypatch.chdir(tmp_path)
    tasks = []
    create_task = asyncio.create_task

    def spawn(coro):
        task = create_task(coro)
        tasks.append(task)
        return task

    monkeypatch.setattr(routes, "_ACTIVE_MISSIONS", {})
    monkeypatch.setattr(routes, "asyncio", SimpleNamespace(
        create_task=spawn, CancelledError=asyncio.CancelledError
    ))
    monkeypatch.setattr("nova.api.websocket.broadcast_live_event", AsyncMock())
    return tasks


@pytest.mark.asyncio
async def test_mission_respects_step_limit(mission_tasks):
    agent = AsyncMock()
    agent.generate.return_value = SimpleNamespace(text="result")
    request = MissionLaunchRequest(goal="One step only", max_steps=1)
    launch = await routes.launch_mission(request, agent)
    await asyncio.gather(*mission_tasks)
    assert launch.total_steps <= 1


@pytest.mark.asyncio
async def test_provider_failure_cannot_produce_success(mission_tasks):
    agent = AsyncMock()
    agent.generate.side_effect = RuntimeError("model offline")
    launch = await routes.launch_mission(MissionLaunchRequest(goal="Check failure"), agent)
    await asyncio.gather(*mission_tasks)
    detail = await routes.get_mission_detail(launch.mission_id)
    assert detail.status == "FAILED", detail.summary


@pytest.mark.asyncio
async def test_completed_mission_only_lists_written_reports(mission_tasks, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    agent = AsyncMock()
    agent.generate.return_value = SimpleNamespace(text="result")
    launch = await routes.launch_mission(MissionLaunchRequest(goal="Write report"), agent)
    await asyncio.gather(*mission_tasks)
    detail = await routes.get_mission_detail(launch.mission_id)
    assert detail.status == "COMPLETED"
    assert detail.artifacts
    missing = [path for path in detail.artifacts if not Path(path).is_file()]
    assert not missing, f"Listed reports that do not exist: {missing}"


@pytest.mark.asyncio
@pytest.mark.parametrize("during_summary", [False, True])
async def test_stop_during_final_step_is_terminal(mission_tasks, during_summary):
    agent = AsyncMock()
    started = asyncio.Event()
    release = asyncio.Event()

    async def generate(**kwargs):
        if agent.generate.await_count == launch.total_steps + int(during_summary):
            started.set()
            await release.wait()
        return SimpleNamespace(text="result")

    agent.generate.side_effect = generate
    launch = await routes.launch_mission(MissionLaunchRequest(goal="Check stop"), agent)
    try:
        await asyncio.wait_for(started.wait(), timeout=3)
        stopped = await routes.stop_mission(launch.mission_id)
        assert stopped.status == "STOPPED"
    finally:
        release.set()
        await asyncio.gather(*mission_tasks, return_exceptions=True)
    detail = await routes.get_mission_detail(launch.mission_id)
    assert detail.status == "STOPPED"
    assert not detail.artifacts


def test_snapshot_rejects_unreadable_baseline(tmp_path):
    original = tmp_path / "notes"
    original.write_text("original")
    manager = WorkspaceSnapshotManager(tmp_path)
    with patch.object(Path, "read_bytes", side_effect=PermissionError):
        with pytest.raises(PermissionError):
            manager.capture_snapshot()
    assert original.read_text() == "original"


def test_scoped_rollback_uses_capture_exclusions_and_reports_errors(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    manager = WorkspaceSnapshotManager(tmp_path)
    before = manager.capture_snapshot(subdirectories=["src"])
    (src / "generated").touch()
    (tmp_path / "outside").touch()
    manager.ignored_dirs = {"src"}
    with patch.object(Path, "unlink", side_effect=PermissionError):
        report = manager.rollback(before)
    assert report["status"] == "partial"
    assert report["failed"] == ["src/generated"]
    manager.rollback(before)
    assert (tmp_path / "outside").exists()
    assert not (src / "generated").exists()


def test_restore_rejects_invalid_sqlite_and_pending_journal(tmp_path):
    db = tmp_path / "database.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE notes (body TEXT)")
    conn.close()
    original = db.read_bytes()
    backup = MemoryBackupManager.create_backup(db, tmp_path / "backups")
    journal = tmp_path / "database.db-wal"
    journal.touch()
    with pytest.raises(RuntimeError, match="checkpoint"):
        MemoryBackupManager.restore_backup(backup, db)
    journal.unlink()
    backup.write_bytes(b"invalid sqlite")
    backup.with_suffix(".db.sha256").write_text(MemoryBackupManager.compute_sha256(backup))
    with pytest.raises(sqlite3.DatabaseError):
        MemoryBackupManager.restore_backup(backup, db)
    assert db.read_bytes() == original
    assert not list(tmp_path.glob(".nova-restore-*"))


@pytest.mark.asyncio
async def test_plan_only_and_unsupported_approval(mission_tasks):
    from fastapi import HTTPException

    agent = AsyncMock()
    preview = await routes.launch_mission(MissionLaunchRequest(goal="Preview", dry_run=True), agent)
    assert preview.status == "PLANNED"
    assert not mission_tasks
    with pytest.raises(HTTPException) as exc:
        await routes.launch_mission(MissionLaunchRequest(goal="Check", interactive=True), agent)
    assert exc.value.status_code == 422
    agent.generate.assert_not_called()


@pytest.mark.asyncio
async def test_report_write_failure(mission_tasks):
    agent = AsyncMock()
    agent.generate.return_value = SimpleNamespace(text="draft")
    with patch.object(routes, "_write_report", side_effect=PermissionError):
        launch = await routes.launch_mission(MissionLaunchRequest(goal="Report"), agent)
        await asyncio.gather(*mission_tasks)
    detail = await routes.get_mission_detail(launch.mission_id)
    assert detail.status == "FAILED"
    assert not detail.artifacts


@pytest.mark.asyncio
async def test_completed_ingestions_reach_report(mission_tasks):
    db = Path("data/memory/nova_memory.db")
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(db)
    try:
        with conn:
            conn.executescript("""
                CREATE TABLE scraped_documents (url TEXT, status TEXT);
                CREATE TABLE document_chunks (document_url TEXT, text TEXT, created_at TEXT);
                INSERT INTO scraped_documents VALUES ('https://example.org', 'completed'), ('excluded', 'quarantined');
                INSERT INTO document_chunks VALUES ('https://example.org','Saturn has rings','1'), ('excluded','Saturn','2');
            """)
    finally:
        conn.close()
    agent = AsyncMock()
    agent.generate.return_value = SimpleNamespace(text="Saturn has rings [1].")
    launch = await routes.launch_mission(MissionLaunchRequest(goal="Saturn", max_steps=1), agent)
    await asyncio.gather(*mission_tasks)
    detail = await routes.get_mission_detail(launch.mission_id)
    assert detail.sources == ["https://example.org"]
    assert "Saturn has rings" in agent.generate.await_args_list[0].kwargs["message"]
    assert "https://example.org" in Path(detail.artifacts[0]).read_text(encoding="utf-8")


def test_retrieved_references_do_not_verify_training_claims():
    from nova.learning.schemas import EvidenceReference, SourceType, VerificationState
    from nova.training.candidate_collector import CandidateCollector
    from nova.training.quality_gate import QualityGate, QualityRejectionCode

    reference = EvidenceReference(source_type=SourceType.EXTERNAL_SOURCE, snippet="Saturn has rings.")
    sample = CandidateCollector().collect_research_summary(
        query="Describe the rings of Saturn", summary="A generated draft that still needs review.",
        evidence_refs=[reference], source_id="test",
    )
    assert sample.verification_state == VerificationState.UNKNOWN
    assert sample.confidence == 0
    verdict = QualityGate().evaluate(sample)
    assert not verdict.passed
    assert QualityRejectionCode.UNSUPPORTED_CLAIM in verdict.rejection_reasons
