"""Unit tests for CLI subcommands `nova web train` and `nova web list` (Story 22.4)."""

import json
from pathlib import Path
import sqlite3
import pytest

from nova.cli.main import main, build_parser
from nova.scraping.pipeline import WebIngestionPipeline


def _seed_test_database(db_path: Path) -> None:
    pipeline = WebIngestionPipeline(db_path=str(db_path))
    pipeline.init_sync_schema()

    conn = sqlite3.connect(str(db_path))
    with conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO scraped_documents
            (url, title, content_hash, raw_char_count, cleaned_char_count, status, source_type, risk_score, fetched_at, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "https://arxiv.org/abs/2305.14314",
                "QLoRA Paper",
                "mockhash123",
                500,
                450,
                "completed",
                "academic_paper",
                0.0,
                "2026-08-16T12:00:00Z",
                "{}",
            ),
        )
        conn.execute(
            """
            INSERT INTO document_chunks
            (chunk_id, document_url, chunk_index, total_chunks, text, token_count, chunk_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "chunk-001",
                "https://arxiv.org/abs/2305.14314",
                0,
                1,
                (
                    "QLoRA introduces 4-bit NormalFloat (NF4) data type, Double Quantization, and Paged Optimizers "
                    "to reduce the memory footprint of fine-tuning large language models on local GPUs without quality loss."
                ),
                35,
                "chunkhash123",
                "2026-08-16T12:00:00Z",
            ),
        )
    conn.close()


def test_cli_web_list_empty(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    """TC-22.4.06: `nova web list` with zero indexed records outputs informative message."""
    db_path = tmp_path / "test_empty_memory.db"
    exit_code = main(["web", "list", "--db-path", str(db_path)])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "No web sources indexed" in captured.out


def test_cli_web_train_with_source(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    """TC-22.4.01: `nova web train` runs end-to-end training and export."""
    db_path = tmp_path / "test_memory.db"
    output_dir = tmp_path / "candidates"
    export_dir = tmp_path / "exported"

    _seed_test_database(db_path)

    exit_code = main([
        "web", "train",
        "--db-path", str(db_path),
        "--output-dir", str(output_dir),
        "--export-dir", str(export_dir),
        "--provider", "mock",
        "--max-steps", "5",
    ])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "WEB QLORA TRAINING & EXPORT COMPLETE" in captured.out
    assert "Peak VRAM" in captured.out


def test_cli_web_train_json_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    """TC-22.4.01: `nova web train --json` returns structured JSON response."""
    db_path = tmp_path / "test_memory_json.db"
    output_dir = tmp_path / "candidates_json"
    export_dir = tmp_path / "exported_json"

    _seed_test_database(db_path)

    exit_code = main([
        "web", "train",
        "--db-path", str(db_path),
        "--output-dir", str(output_dir),
        "--export-dir", str(export_dir),
        "--provider", "mock",
        "--max-steps", "5",
        "--json",
    ])

    assert exit_code == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out.strip())
    assert data["status"] == "completed"
    assert data["total_steps"] == 5
    assert "modelfile" in data
    assert "hf_bundle" in data
