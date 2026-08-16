"""Unit tests for CLI `nova web search` subcommand (Sprint 23)."""

import json
from pathlib import Path
import pytest

from nova.cli.main import main


def test_cli_web_search_mock_output(capsys: pytest.CaptureFixture[str], tmp_path: Path):
    """TC-23.4.01 & TC-23.4.03: CLI search execution with mock provider and json output."""
    dossier_dir = str(tmp_path / "dossiers")
    db_file = str(tmp_path / "cli_test.db")

    argv = [
        "web",
        "search",
        "quantum computing algorithms",
        "--provider",
        "mock",
        "--max-sources",
        "3",
        "--no-crawl",
        "--output-dir",
        dossier_dir,
        "--db-path",
        db_file,
        "--json",
    ]

    ret = main(argv)
    assert ret == 0

    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert payload["query"] == "quantum computing algorithms"
    assert len(payload["search_results"]) == 3
    assert payload["search_results"][0]["source_engine"] == "mock"
    assert payload["dossier"] is not None


def test_cli_web_search_with_dossier_generation(capsys: pytest.CaptureFixture[str], tmp_path: Path):
    """TC-23.4.02: CLI search with --dossier flag creates markdown file on disk."""
    dossier_dir = str(tmp_path / "dossiers")
    db_file = str(tmp_path / "cli_dossier_test.db")

    argv = [
        "web",
        "search",
        "transformer attention mechanisms",
        "--provider",
        "mock",
        "--max-sources",
        "2",
        "--dossier",
        "--no-crawl",
        "--output-dir",
        dossier_dir,
        "--db-path",
        db_file,
    ]

    ret = main(argv)
    assert ret == 0

    captured = capsys.readouterr()
    assert "AUTONOMOUS WEB SEARCH & RESEARCH DOSSIER" in captured.out
    assert "EXECUTIVE DOSSIER SUMMARY:" in captured.out
    assert "Dossier report saved to:" in captured.out
