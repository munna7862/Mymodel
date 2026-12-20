"""Unit tests for CLI commands for DPO Training, Hot-Reloading, and Canary Rollback."""

import json
from pathlib import Path
import pytest

from nova.cli.main import main


def test_cli_training_dpo_run(tmp_path: Path, capsys):
    """Test 'nova training dpo' CLI execution."""
    out_dir = tmp_path / "adapters"
    ret = main([
        "training",
        "dpo",
        "--output-dir", str(out_dir),
        "--epochs", "1",
        "--json",
    ])
    assert ret == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["epochs"] == 1
    assert data["pairs_mined"] >= 1
    assert "adapter_dir" in data


def test_cli_model_canary_status(capsys):
    """Test 'nova model canary status' CLI execution."""
    ret = main([
        "model",
        "canary",
        "status",
        "--model-tag", "nova-champion:latest",
        "--baseline-latency", "100.0",
        "--json",
    ])
    assert ret == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["model_tag"] == "nova-champion:latest"
    assert data["baseline_latency_ms"] == 100.0


def test_cli_model_canary_rollback(tmp_path: Path, capsys):
    """Test 'nova model canary rollback' CLI execution."""
    from nova.training.model_registry import ModelRegistry, ChampionVersion, ChampionStatus
    reg_dir = tmp_path / "registry"
    champ_dir = tmp_path / "champ"
    registry = ModelRegistry(registry_dir=reg_dir, champion_dir=champ_dir)

    v1 = ChampionVersion(version="v1", model_id="candidate_1", base_model_name_or_path="base", overall_score=0.85, status=ChampionStatus.PREVIOUS)
    v2 = ChampionVersion(version="v2", model_id="candidate_2", base_model_name_or_path="base", overall_score=0.90, status=ChampionStatus.ACTIVE, previous_champion_version="v1")

    registry._manifest.versions["v1"] = v1
    registry._manifest.versions["v2"] = v2
    registry._manifest.active_champion_version = "v2"
    registry._save_manifest(registry._manifest)
    registry._update_pointer_file(registry._manifest.active_champion_version)

    ret = main([
        "model",
        "canary",
        "rollback",
        "--registry-dir", str(reg_dir),
        "--champion-dir", str(champ_dir),
        "--reason", "CLI test rollback",
        "--json",
    ])
    assert ret == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["version"] == "v1"
    assert data["status"] == "ACTIVE"
    pointer = json.loads((champ_dir / "active_champion.json").read_text(encoding="utf-8"))
    assert pointer["active_version"] == "v1"
