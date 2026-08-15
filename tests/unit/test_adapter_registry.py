"""Unit tests for Candidate Adapter Registry and Champion Protection Firewall."""

import json
import pytest
from pathlib import Path

from nova.training.adapter_registry import (
    AdapterRegistryError,
    CandidateAdapterRegistry,
    CandidateExistsError,
    CandidateMetadata,
    CandidateNotFoundError,
    CandidateStatus,
    ChampionImmutabilityError,
    SecurityViolationError,
)


@pytest.fixture
def test_dirs(tmp_path: Path):
    candidates_dir = tmp_path / "models" / "candidates"
    champion_dir = tmp_path / "models" / "champion"
    candidates_dir.mkdir(parents=True, exist_ok=True)
    champion_dir.mkdir(parents=True, exist_ok=True)
    return candidates_dir, champion_dir


@pytest.fixture
def dummy_adapter_dir(tmp_path: Path) -> Path:
    adapter_src = tmp_path / "scratch_adapter"
    adapter_src.mkdir(parents=True, exist_ok=True)

    peft_config = {
        "peft_type": "LORA",
        "base_model_name_or_path": "cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        "r": 8,
        "lora_alpha": 16,
        "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj"],
    }
    with open(adapter_src / "adapter_config.json", "w") as f:
        json.dump(peft_config, f)

    with open(adapter_src / "adapter_model.bin", "w") as f:
        json.dump({"weights_hash": "dummy_weights_123"}, f)

    manifest = {
        "base_model_name_or_path": "cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        "base_model_revision": "main",
        "initial_loss": 2.75,
        "final_loss": 1.35,
        "peak_vram_mb": 2950.0,
        "total_training_time_sec": 30.0,
        "manifest_sha256": "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890",
        "validation_metrics": {"eval_loss": 1.42, "perplexity": 4.14},
    }
    with open(adapter_src / "training_run_manifest.json", "w") as f:
        json.dump(manifest, f)

    return adapter_src


# ============================================================================
# Category A: Candidate Registration & Lifecycle
# ============================================================================

def test_register_candidate_adapter(test_dirs, dummy_adapter_dir):
    candidates_dir, champion_dir = test_dirs
    registry = CandidateAdapterRegistry(base_dir=candidates_dir, champion_dir=champion_dir)

    meta = registry.register_candidate(
        candidate_id="candidate-01",
        adapter_source_dir=dummy_adapter_dir,
        base_model_name_or_path="cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
    )

    assert meta.candidate_id == "candidate-01"
    assert meta.status == CandidateStatus.REGISTERED
    assert meta.final_loss == 1.35
    assert meta.peak_vram_mb == 2950.0
    assert "adapter_config.json" in meta.adapter_files
    assert "adapter_model.bin" in meta.adapter_files

    # Check retrieval
    fetched = registry.get_candidate("candidate-01")
    assert fetched.candidate_id == "candidate-01"


def test_list_candidates_and_status_filtering(test_dirs, dummy_adapter_dir):
    candidates_dir, champion_dir = test_dirs
    registry = CandidateAdapterRegistry(base_dir=candidates_dir, champion_dir=champion_dir)

    registry.register_candidate("candidate-01", dummy_adapter_dir, "base_model_1")
    registry.register_candidate("candidate-02", dummy_adapter_dir, "base_model_1")

    all_cands = registry.list_candidates()
    assert len(all_cands) == 2

    # Update status
    registry.update_status("candidate-01", CandidateStatus.EVALUATING, notes="Benchmarking on GSM8K")
    eval_cands = registry.list_candidates(status=CandidateStatus.EVALUATING)
    assert len(eval_cands) == 1
    assert eval_cands[0].candidate_id == "candidate-01"
    assert eval_cands[0].notes == "Benchmarking on GSM8K"


def test_duplicate_candidate_rejection(test_dirs, dummy_adapter_dir):
    candidates_dir, champion_dir = test_dirs
    registry = CandidateAdapterRegistry(base_dir=candidates_dir, champion_dir=champion_dir)

    registry.register_candidate("candidate-unique", dummy_adapter_dir, "base_model_1")
    with pytest.raises(CandidateExistsError, match="is already registered"):
        registry.register_candidate("candidate-unique", dummy_adapter_dir, "base_model_1", overwrite=False)


def test_candidate_adapter_reload(test_dirs, dummy_adapter_dir):
    candidates_dir, champion_dir = test_dirs
    registry = CandidateAdapterRegistry(base_dir=candidates_dir, champion_dir=champion_dir)

    registry.register_candidate("candidate-reload-test", dummy_adapter_dir, "base_model_1")
    handle = registry.load_candidate_adapter("candidate-reload-test")

    assert handle["candidate_id"] == "candidate-reload-test"
    assert handle["is_ready_for_eval"] is True
    assert handle["peft_config"]["r"] == 8


def test_candidate_deletion(test_dirs, dummy_adapter_dir):
    candidates_dir, champion_dir = test_dirs
    registry = CandidateAdapterRegistry(base_dir=candidates_dir, champion_dir=champion_dir)

    registry.register_candidate("candidate-to-delete", dummy_adapter_dir, "base_model_1")
    assert len(registry.list_candidates()) == 1

    success = registry.delete_candidate("candidate-to-delete")
    assert success is True
    assert len(registry.list_candidates()) == 0

    with pytest.raises(CandidateNotFoundError):
        registry.get_candidate("candidate-to-delete")


# ============================================================================
# Category B: Champion Immutability & Security Firewall Tests
# ============================================================================

def test_champion_immutability_firewall_direct_target(tmp_path: Path, dummy_adapter_dir):
    """Firewall Invariant: Candidate directory cannot target champion storage."""
    champ_dir = tmp_path / "models" / "champion"
    champ_dir.mkdir(parents=True, exist_ok=True)

    with pytest.raises(ChampionImmutabilityError, match="targets champion storage"):
        CandidateAdapterRegistry(base_dir=champ_dir, champion_dir=champ_dir)


def test_security_violation_path_traversal(test_dirs, dummy_adapter_dir):
    """Security Invariant: Reject candidate IDs containing traversal patterns."""
    candidates_dir, champion_dir = test_dirs
    registry = CandidateAdapterRegistry(base_dir=candidates_dir, champion_dir=champion_dir)

    with pytest.raises(SecurityViolationError, match="Invalid candidate_id"):
        registry.register_candidate("../champion", dummy_adapter_dir, "base_model")

    with pytest.raises(SecurityViolationError, match="Invalid candidate_id"):
        registry.register_candidate("sub/dir", dummy_adapter_dir, "base_model")
