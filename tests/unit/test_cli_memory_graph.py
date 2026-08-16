"""Unit tests for 'nova memory graph' and 'nova memory reconcile' CLI subcommands (Sprint 24)."""

import json
import pytest
from pathlib import Path
from tempfile import TemporaryDirectory

from nova.cli.main import build_parser, run_memory_command
from nova.memory.knowledge_graph import KnowledgeGraphStore
from nova.memory.models import RelationEdgeCreate


@pytest.mark.asyncio
async def test_cli_memory_graph_ascii_and_json(capsys):
    """TC-24.4.01 & TC-24.4.02: Test CLI graph query in ASCII and JSON formats."""
    with TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / "test_kg.db"
        store = KnowledgeGraphStore(db_url=f"sqlite+aiosqlite:///{db_path}")
        await store.initialize()
        await store.add_relation(RelationEdgeCreate(subject="Python", predicate="is_a", object="Language"))

        await store.close()

        # Test ASCII format
        parser = build_parser()
        args = parser.parse_args(["memory", "graph", "--entity", "Python", "--db-path", str(db_path)])
        rc = await run_memory_command(args)
        assert rc == 0
        captured = capsys.readouterr().out
        assert "KNOWLEDGE GRAPH SUBGRAPH" in captured
        assert "Python" in captured
        assert "Language" in captured

        # Test JSON format
        args_json = parser.parse_args(["memory", "graph", "--entity", "Python", "--format", "json", "--db-path", str(db_path)])
        rc_json = await run_memory_command(args_json)
        assert rc_json == 0
        captured_json = capsys.readouterr().out
        data = json.loads(captured_json)
        assert "nodes" in data
        assert "edges" in data
        assert len(data["nodes"]) >= 2


@pytest.mark.asyncio
async def test_cli_memory_reconcile_and_export(capsys):
    """TC-24.4.03 & TC-24.4.04: Test CLI reconcile audit and graph export."""
    with TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / "test_reconcile.db"
        export_path = Path(tmp_dir) / "exported_kg.json"

        store = KnowledgeGraphStore(db_url=f"sqlite+aiosqlite:///{db_path}")
        await store.initialize()
        await store.add_relation(RelationEdgeCreate(subject="France", predicate="capital_of", object="Paris", confidence=0.99))
        await store.close()

        # Reconcile CLI
        parser = build_parser()
        args_rec = parser.parse_args(["memory", "reconcile", "--db-path", str(db_path)])
        rc_rec = await run_memory_command(args_rec)
        assert rc_rec == 0
        captured_rec = capsys.readouterr().out
        assert "TRUTH MAINTENANCE SYSTEM" in captured_rec

        # Export CLI
        args_exp = parser.parse_args(["memory", "export", "--output", str(export_path), "--db-path", str(db_path)])
        rc_exp = await run_memory_command(args_exp)
        assert rc_exp == 0
        assert export_path.exists()
        exported_data = json.loads(export_path.read_text(encoding="utf-8"))
        assert "nodes" in exported_data
        assert "edges" in exported_data
