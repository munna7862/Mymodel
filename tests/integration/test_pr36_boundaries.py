"""Boundary cases for the Sprint 28 CLI, recovery and dashboard changes."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from starlette.testclient import TestClient

from nova.api.app import create_app
from nova.cli.main import build_parser, main, resolve_model_provider
from nova.cli.plan_cmd import run_plan_command
from nova.memory.backup import MemoryBackupManager
from nova.model.mock import MockProvider
from nova.tools.local_research import LocalResearchTool


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "selected"
    target.mkdir()
    return target


async def run_write_plan(workspace: Path) -> int:
    args = build_parser().parse_args(["plan", "Save output", "--workspace-dir", str(workspace)])
    plan = [{
        "step_id": "save",
        "title": "Save output",
        "tool_name": "workspace_write_file",
        "tool_parameters": {"path": "output.txt", "content": "new"},
        "dependencies": [],
    }]
    return await run_plan_command(args, provider=MockProvider(default_response=json.dumps(plan)))


@pytest.mark.asyncio
async def test_plan_writes_only_inside_selected_workspace(workspace: Path) -> None:
    Path("output.txt").write_text("existing")
    assert await run_write_plan(workspace) == 0
    assert Path("output.txt").read_text() == "existing"
    assert (workspace / "output.txt").read_text() == "new"
    assert not Path("data/security/tool_audit.log").exists()
    assert (workspace / "data/security/tool_audit.log").is_file()


@pytest.mark.asyncio
async def test_unreadable_baseline_stops_plan(workspace: Path, capsys) -> None:
    (workspace / "existing.txt").touch()
    with patch.object(Path, "read_bytes", side_effect=PermissionError("unreadable")):
        assert await run_write_plan(workspace) == 1
    assert not (workspace / "output.txt").exists()
    assert "CLEAN" not in capsys.readouterr().out


def test_distinct_backups_in_same_second_preserve_both_versions(tmp_path: Path) -> None:
    db = tmp_path / "notes.db"
    backups = tmp_path / "backups"
    with closing(sqlite3.connect(db)) as conn, patch("nova.memory.backup.datetime") as clock:
        clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE notes (value INTEGER)")
        conn.commit()
        paths = []
        for version in (1, 2):
            conn.execute("INSERT INTO notes VALUES (?)", (version,))
            conn.commit()
            paths.append(MemoryBackupManager.create_backup(db, backups))
    assert paths[0] != paths[1]
    for version, source in enumerate(paths, start=1):
        target = tmp_path / f"restored-{version}.db"
        MemoryBackupManager.restore_backup(source, target)
        with closing(sqlite3.connect(target)) as restored:
            assert restored.execute("SELECT count(*) FROM notes").fetchone() == (version,)


def test_backup_refuses_invalid_input(tmp_path: Path) -> None:
    db = tmp_path / "broken.db"
    db.write_bytes(b"This is an invalid SQLite database")
    backups = tmp_path / "backups"
    assert main(["backup", "create", "--db-path", str(db), "--backup-dir", str(backups)]) == 1
    assert not list(backups.iterdir())


def test_app_missions_are_independent() -> None:
    with TestClient(create_app()) as first, TestClient(create_app()) as second:
        result = first.post("/api/v1/missions", json={"goal": "preview", "dry_run": True})
        assert result.status_code == 202
        key = result.json()["mission_id"]
        assert second.get("/api/v1/missions").json() == []
        assert second.get(f"/api/v1/missions/{key}").status_code == 404
        assert second.post(f"/api/v1/missions/{key}/stop").status_code == 404


def test_app_stream_history_is_independent() -> None:
    with TestClient(create_app()) as first, TestClient(create_app()) as second:
        with first.websocket_connect("/ws/live") as ws:
            ws.receive_json()
            ws.send_json({"action": "emit", "event": {"category": "mission", "content": "preview"}})
            ws.receive_json()
            ws.receive_json()
        with second.websocket_connect("/ws/live") as ws:
            assert ws.receive_json()["history"] == []


def test_provider_preserves_requested_model_tag() -> None:
    args = build_parser().parse_args(["serve", "--provider", "ollama", "--model", "example:3b"])
    with patch("socket.create_connection"), patch("httpx.Client") as client:
        response = client.return_value.__enter__.return_value.get.return_value
        response.status_code = 200
        response.json.return_value = {"models": [{"name": "example:70b"}]}
        assert resolve_model_provider(args).model_name == "example:3b"


@pytest.mark.parametrize("term", ["Saturn", "AI"])
def test_local_search_finds_terms_late_in_chunks(tmp_path: Path, term: str) -> None:
    db = tmp_path / "ingested.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript("""
            CREATE TABLE scraped_documents (url TEXT, status TEXT);
            CREATE TABLE document_chunks (document_url TEXT, text TEXT, created_at TEXT);
            INSERT INTO scraped_documents VALUES ('https://example.org', 'completed');
        """)
        conn.execute(
            "INSERT INTO document_chunks VALUES (?, ?, ?)",
            ("https://example.org", "Neutral introduction. " * 65 + term, "2026-01-01"),
        )
        conn.commit()
    hits = LocalResearchTool(db).run(term)
    assert len(hits) == 1
    assert term in hits[0]["excerpt"]
    assert len(hits[0]["excerpt"]) <= 800
