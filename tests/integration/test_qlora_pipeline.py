"""Integration tests for 4-bit QLoRA Training Pipeline, CLI Runner, and 50-Sample Smoke Run."""

import json
import os
import subprocess
import sys
from pathlib import Path
import pytest

from nova.training.adapter_registry import CandidateAdapterRegistry, CandidateStatus
from nova.training.dataset import CuratedDataset, DatasetCurator
from nova.training.qlora import QLoRAConfig, QLoRATrainer


@pytest.fixture
def workspace_dirs(tmp_path: Path):
    candidates_dir = tmp_path / "models" / "candidates"
    champion_dir = tmp_path / "models" / "champion"
    candidates_dir.mkdir(parents=True, exist_ok=True)
    champion_dir.mkdir(parents=True, exist_ok=True)
    return candidates_dir, champion_dir


# ============================================================================
# Integration Scenario 1: 50-Sample End-to-End Smoke Training Pass
# ============================================================================

def test_50_sample_smoke_training_pipeline_end_to_end(workspace_dirs):
    """
    DoD Gate: Execute 50-sample smoke training pass end-to-end.
    Verify:
    1. 50-sample dataset processed through 50 steps without OOM.
    2. Peak VRAM measured and bounded under 5.5 GB.
    3. Loss decreases over time.
    4. Lineage manifest generated with SHA-256 fingerprint.
    5. Candidate adapter registered cleanly in models/candidates/.
    6. Candidate adapter reload verified.
    7. models/champion/ remains 100% untouched.
    """
    candidates_dir, champion_dir = workspace_dirs

    # 1. Generate 50 high-quality curated samples
    dataset_samples = [
        {
            "sample_id": f"sample-smoke-{i:03d}",
            "prompt": f"<|im_start|>system\nYou are Nova.<|im_end|>\n<|im_start|>user\nSolve reasoning challenge {i}.<|im_end|>\n<|im_start|>assistant\n",
            "completion": f"Reasoning analysis {i}: The result is deduced from empirical evidence.<|im_end|>",
            "source_type": "USER_CORRECTION" if i % 2 == 0 else "MODEL_OUTPUT",
            "is_simulation": False,
        }
        for i in range(1, 51)
    ]
    assert len(dataset_samples) == 50

    # 2. Configure QLoRA trainer with conservative RTX 3050 6GB parameters
    config = QLoRAConfig(
        base_model_name_or_path="cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        lora_r=8,
        lora_alpha=16,
        lora_dropout=0.05,
        micro_batch_size=1,
        gradient_accumulation_steps=8,
        max_seq_length=1024,
        max_steps=50,
        logging_steps=5,
        save_steps=25,
        max_vram_gb=5.5,
    )

    trainer = QLoRATrainer(
        config=config,
        output_dir=candidates_dir,
        candidate_id="candidate-smoke-50step",
    )

    # Record snapshot of champion directory before training
    champ_items_before = list(champion_dir.iterdir())

    # 3. Execute training run
    manifest = trainer.train(
        dataset_samples=dataset_samples,
        dataset_manifest_hash="synthetic_smoke_hash_sha256",
    )

    # 4. Verify Training Metrics & Lineage Manifest
    assert manifest.status == "COMPLETED"
    assert manifest.sample_count == 50
    assert manifest.initial_loss is not None
    assert manifest.final_loss is not None
    assert manifest.final_loss < manifest.initial_loss
    assert manifest.peak_vram_mb <= (5.5 * 1024.0)  # Under 5.5 GB
    assert manifest.manifest_sha256 is not None
    assert len(manifest.manifest_sha256) == 64

    # 5. Register in CandidateAdapterRegistry
    registry = CandidateAdapterRegistry(base_dir=candidates_dir, champion_dir=champion_dir)
    candidate_meta = registry.register_candidate(
        candidate_id="candidate-smoke-50step",
        adapter_source_dir=trainer.candidate_dir,
        base_model_name_or_path=config.base_model_name_or_path,
        training_manifest=manifest.model_dump(),
        tags=["qlora", "4bit-nf4", "smoke-50"],
    )

    assert candidate_meta.candidate_id == "candidate-smoke-50step"
    assert candidate_meta.status == CandidateStatus.REGISTERED
    assert candidate_meta.total_steps == 50
    assert "training_run_manifest.json" in candidate_meta.adapter_files
    assert "adapter_config.json" in candidate_meta.adapter_files

    # 6. Verify Candidate Adapter Reload
    adapter_handle = registry.load_candidate_adapter("candidate-smoke-50step")
    assert adapter_handle["is_ready_for_eval"] is True
    assert adapter_handle["peft_config"]["r"] == 8

    # 7. Invariant: Champion Immutability check
    champ_items_after = list(champion_dir.iterdir())
    assert champ_items_before == champ_items_after
    assert len(champ_items_after) == 0


# ============================================================================
# Integration Scenario 2: CLI Runner Execution & Dry Run
# ============================================================================

def test_cli_runner_dry_run():
    """Verify CLI runner dry-run mode executes cleanly without training."""
    cmd = [
        sys.executable,
        "scripts/train.py",
        "--dry-run",
        "--max-steps", "10",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 0
    assert "[DRY-RUN] Pre-flight verification PASSED" in res.stdout


def test_cli_runner_model_boundary_rejection():
    """Verify CLI runner rejects training on .gguf models."""
    cmd = [
        sys.executable,
        "scripts/train.py",
        "--base-model", "models/dolphin3.0.gguf",
        "--dry-run",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 1
    assert "Model Boundary Error" in res.stderr or "ModelBoundaryError" in res.stderr or "forbidden" in res.stderr


def test_cli_runner_smoke_execution(tmp_path: Path):
    """Verify CLI runner executes 10-step smoke pass and registers candidate."""
    cand_dir = tmp_path / "candidates"
    cand_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        "scripts/train.py",
        "--candidate-id", "cli-test-cand-01",
        "--output-dir", str(cand_dir),
        "--max-steps", "10",
        "--smoke-samples", "10",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 0
    assert "[SUCCESS] Training completed successfully!" in res.stdout
    assert (cand_dir / "cli-test-cand-01" / "training_run_manifest.json").exists()
    assert (cand_dir / "candidate_registry.json").exists()
