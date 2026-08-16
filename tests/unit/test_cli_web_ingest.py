"""Unit tests for 'nova web ingest' and 'nova web list' CLI subcommands."""

import io
import json
import pytest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from nova.cli.main import main
from nova.scraping.schemas import IngestionResult, IngestionStatus, SecurityAuditResult


def test_tc_21_5_05_cli_web_ingest_stdout(tmp_path: Path):
    """TC-21.5.05: Execute CLI command 'nova web ingest <url>' with standard output formatting."""
    db_file = tmp_path / "cli_test.db"

    mock_result = IngestionResult(
        document_id="doc-12345",
        url="https://test.local/doc",
        title="Test Title",
        status=IngestionStatus.COMPLETED,
        chunks_count=3,
        total_tokens=1500,
        security_audit=SecurityAuditResult(is_safe=True, risk_score=0.0),
        duration_seconds=0.15,
    )

    with patch("nova.scraping.pipeline.WebIngestionPipeline.ingest_url", return_value=mock_result):
        buf = io.StringIO()
        with redirect_stdout(buf):
            exit_code = main(["web", "ingest", "https://test.local/doc", "--db-path", str(db_file)])

        output = buf.getvalue()
        assert exit_code == 0
        assert "WEB INGESTION REPORT" in output
        assert "Test Title" in output
        assert "COMPLETED" in output
        assert "3 (1500 total tokens)" in output


def test_tc_21_5_06_cli_web_ingest_json(tmp_path: Path):
    """TC-21.5.06: Execute CLI command 'nova web ingest <url> --json'."""
    db_file = tmp_path / "cli_test_json.db"

    mock_result = IngestionResult(
        document_id="doc-json-999",
        url="https://test.local/json-doc",
        title="JSON Title",
        status=IngestionStatus.COMPLETED,
        chunks_count=2,
        total_tokens=800,
        security_audit=SecurityAuditResult(is_safe=True, risk_score=0.0),
        duration_seconds=0.22,
    )

    with patch("nova.scraping.pipeline.WebIngestionPipeline.ingest_url", return_value=mock_result):
        buf = io.StringIO()
        with redirect_stdout(buf):
            exit_code = main(["web", "ingest", "https://test.local/json-doc", "--db-path", str(db_file), "--json"])

        output = buf.getvalue().strip()
        assert exit_code == 0
        data = json.loads(output)
        assert data["document_id"] == "doc-json-999"
        assert data["status"] == "completed"
        assert data["chunks_count"] == 2


def test_cli_web_list(tmp_path: Path):
    """Test 'nova web list' command."""
    db_file = tmp_path / "cli_list.db"

    mock_docs = [
        {"url": "https://test.org/a", "title": "Doc A", "status": "completed", "cleaned_char_count": 500},
        {"url": "https://test.org/b", "title": "Doc B", "status": "quarantined", "cleaned_char_count": 120},
    ]

    with patch("nova.scraping.pipeline.WebIngestionPipeline.list_documents", return_value=mock_docs):
        buf = io.StringIO()
        with redirect_stdout(buf):
            exit_code = main(["web", "list", "--db-path", str(db_file)])

        output = buf.getvalue()
        assert exit_code == 0
        assert "Doc A" in output
        assert "Doc B" in output
        assert "COMPLETED" in output
        assert "QUARANTINED" in output
