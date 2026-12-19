"""Unit tests for Project NOVA CLI."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import pytest

from nova.cli.main import build_parser, main


def test_cli_parser_help() -> None:
    parser = build_parser()
    assert parser.prog == "nova"
    args = parser.parse_args(["status", "--json"])
    assert args.command == "status"
    assert args.json is True


def test_cli_status_command() -> None:
    exit_code = main(["status", "--json"])
    assert exit_code == 0


def test_cli_backup_lifecycle(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    with closing(sqlite3.connect(db_path)) as db:
        db.execute("CREATE TABLE notes (body TEXT)")
    backup_dir = tmp_path / "backups"

    # Create backup
    exit_code_create = main([
        "backup", "create",
        "--db-path", str(db_path),
        "--backup-dir", str(backup_dir),
    ])
    assert exit_code_create == 0

    # List backups
    exit_code_list = main([
        "backup", "list",
        "--backup-dir", str(backup_dir),
    ])
    assert exit_code_list == 0


def test_cli_chat_single_prompt() -> None:
    exit_code = main(["chat", "--prompt", "Hello Nova"])
    assert exit_code == 0
