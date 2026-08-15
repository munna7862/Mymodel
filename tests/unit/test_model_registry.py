"""Unit Tests for Versioned Model Registry & Champion Pointer System."""

import json
from pathlib import Path
import pytest

from nova.training.model_registry import (
    CanaryProbeError,
    ChampionPointerError,
    ChampionStatus,
    ChampionVersion,
    ModelRegistry,
    ModelRegistryError,
    NoPreviousChampionError,
    RegistryCorruptionError,
    SecurityViolationError,
    VersionNotFoundError,
)
from nova.training.promotion import PromotionDecision, PromotionVerdict


def _make_dummy_decision(is_promoted: bool = True, verdict: PromotionVerdict = PromotionVerdict.PROMOTABLE) -> PromotionDecision:
    return PromotionDecision(
        policy_name="test_policy",
        candidate_model="cand_001",
        champion_model="champ_v1",
        benchmark_hash="bench_hash_123",
        verdict=verdict,
        is_promoted=is_promoted,
        overall_delta=0.05,
        overall_relative_delta_pct=6.25,
        candidate_score=0.85,
        champion_score=0.80,
        candidate_hard_fails=0,
    )


def test_registry_initialization_and_initial_champion(tmp_path: Path):
    """Registering initial baseline champion creates v1 and sets pointer file."""
    reg_dir = tmp_path / "models" / "registry"
    champ_dir = tmp_path / "models" / "champion"

    registry = ModelRegistry(registry_dir=reg_dir, champion_dir=champ_dir)
    assert len(registry.list_versions()) == 0

    v1 = registry.register_initial_champion(
        model_id="nova_base_qlora_v1",
        base_model_name_or_path="Qwen/Qwen2.5-0.5B-Instruct",
        overall_score=0.80,
        dimension_scores={"factuality": 0.85, "reasoning": 0.80},
        base_model_hash="sha256_base_111",
        adapter_hash="sha256_adap_111",
        benchmark_hash="sha256_bench_111",
    )

    assert v1.version == "v1"
    assert v1.status == ChampionStatus.ACTIVE
    assert v1.previous_champion_version is None

    # Check active champion getter
    active = registry.get_active_champion()
    assert active.version == "v1"
    assert active.model_id == "nova_base_qlora_v1"

    # Check pointer file content
    pointer_file = champ_dir / "active_champion.json"
    assert pointer_file.exists()
    with open(pointer_file, "r", encoding="utf-8") as f:
        p_data = json.load(f)
    assert p_data["active_version"] == "v1"
    assert p_data["model_id"] == "nova_base_qlora_v1"


def test_version_not_found(tmp_path: Path):
    """Attempting to retrieve nonexistent version raises VersionNotFoundError."""
    reg_dir = tmp_path / "models" / "registry"
    champ_dir = tmp_path / "models" / "champion"
    registry = ModelRegistry(registry_dir=reg_dir, champion_dir=champ_dir)

    with pytest.raises(VersionNotFoundError):
        registry.get_version("v999")


def test_path_traversal_rejection(tmp_path: Path):
    """ChampionVersion schema rejects path traversal and invalid characters."""
    with pytest.raises(SecurityViolationError):
        ChampionVersion(
            version="../../v1",
            model_id="valid_model",
            base_model_name_or_path="test",
            overall_score=0.8,
        )

    with pytest.raises(SecurityViolationError):
        ChampionVersion(
            version="v1",
            model_id="invalid/model/path",
            base_model_name_or_path="test",
            overall_score=0.8,
        )


def test_manifest_corruption_detection(tmp_path: Path):
    """Corrupted manifest file raises RegistryCorruptionError."""
    reg_dir = tmp_path / "models" / "registry"
    champ_dir = tmp_path / "models" / "champion"
    reg_dir.mkdir(parents=True, exist_ok=True)
    manifest_file = reg_dir / "registry_manifest.json"
    manifest_file.write_text("{corrupt_json: invalid", encoding="utf-8")

    with pytest.raises(RegistryCorruptionError):
        ModelRegistry(registry_dir=reg_dir, champion_dir=champ_dir)
