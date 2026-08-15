"""Unit tests for Conservative QLoRA Trainer, Quantization Config, and Lineage Manifest."""

import json
import pytest
from pathlib import Path

from nova.training.qlora import (
    CheckpointCorruptionError,
    ModelBoundaryError,
    QLoRAConfig,
    QLoRAError,
    QLoRATrainer,
    TrainingRunManifest,
    TrainingStepTelemetry,
    VRAMBudgetExceededError,
    VRAMSnapshot,
    get_system_vram_telemetry,
)


@pytest.fixture
def temp_candidate_dir(tmp_path: Path) -> Path:
    candidates = tmp_path / "models" / "candidates"
    candidates.mkdir(parents=True, exist_ok=True)
    return candidates


@pytest.fixture
def sample_dataset() -> list[dict]:
    return [
        {
            "sample_id": f"sample-{i}",
            "prompt": f"User question {i}",
            "completion": f"Assistant verified response {i}",
            "source_type": "USER_CORRECTION",
            "is_simulation": False,
        }
        for i in range(1, 11)
    ]


# ============================================================================
# Category A: Configuration & Model Boundary Tests
# ============================================================================

def test_qlora_config_conservative_defaults():
    """Verify conservative defaults tuned for RTX 3050 6GB envelope."""
    config = QLoRAConfig()
    assert config.lora_r == 8
    assert config.lora_alpha == 16
    assert config.lora_dropout == 0.05
    assert config.micro_batch_size == 1
    assert config.gradient_accumulation_steps == 8
    assert config.max_seq_length == 1024
    assert config.target_modules == ["q_proj", "k_proj", "v_proj", "o_proj"]
    assert config.quantization_type == "nf4"
    assert config.use_double_quant is True
    assert config.compute_dtype == "bfloat16"
    assert config.gradient_checkpointing is True
    assert config.max_vram_gb == 5.5


def test_qlora_config_rejects_gguf_base_model():
    """Model Boundary Invariant: Reject direct training on GGUF models."""
    with pytest.raises(ModelBoundaryError, match="Direct training from GGUF format is forbidden"):
        QLoRAConfig(base_model_name_or_path="dolphin3.0-qwen2.5-3b.Q4_K_M.gguf")

    with pytest.raises(ModelBoundaryError, match="Direct training from GGUF format is forbidden"):
        QLoRAConfig(base_model_name_or_path="models/dolphin.gguf")


def test_qlora_config_accepts_valid_hf_safetensors_model():
    """Accept standard Hugging Face repository identifiers or local directories."""
    config = QLoRAConfig(base_model_name_or_path="cognitivecomputations/Dolphin3.0-Qwen2.5-3b")
    assert config.base_model_name_or_path == "cognitivecomputations/Dolphin3.0-Qwen2.5-3b"


def test_vram_budget_preflight_check(temp_candidate_dir: Path):
    """Verify pre-flight VRAM estimation check."""
    config = QLoRAConfig(max_vram_gb=5.5)
    trainer = QLoRATrainer(config=config, output_dir=temp_candidate_dir)
    res = trainer.validate_hardware_and_budget()
    assert res["status"] == "APPROVED"
    assert res["estimated_vram_gb"] <= 5.5


def test_vram_budget_exceeded_error(temp_candidate_dir: Path):
    """Circuit Breaker: Raise VRAMBudgetExceededError if config requires too much memory."""
    # Set max_vram_gb to 2.0 GB (below the estimated ~3.33 GB required) to trigger circuit breaker
    config = QLoRAConfig(max_vram_gb=2.0)
    trainer = QLoRATrainer(config=config, output_dir=temp_candidate_dir)
    with pytest.raises(VRAMBudgetExceededError, match="exceeds maximum safety budget"):
        trainer.validate_hardware_and_budget()


# ============================================================================
# Category B: Training Execution & Telemetry Tests
# ============================================================================

def test_qlora_training_step_execution_and_telemetry(
    temp_candidate_dir: Path,
    sample_dataset: list[dict],
):
    """Verify training loop execution, loss progression, and telemetry collection."""
    config = QLoRAConfig(max_steps=10, logging_steps=2, save_steps=5)
    trainer = QLoRATrainer(
        config=config,
        output_dir=temp_candidate_dir,
        candidate_id="candidate-test-01",
    )

    telemetry_snapshots = []
    manifest = trainer.train(
        dataset_samples=sample_dataset,
        dataset_manifest_hash="test_dataset_hash_123",
        progress_callback=lambda t: telemetry_snapshots.append(t),
    )

    assert manifest.status == "COMPLETED"
    assert manifest.sample_count == len(sample_dataset)
    assert len(telemetry_snapshots) == 10
    assert manifest.initial_loss is not None
    assert manifest.final_loss is not None
    assert manifest.final_loss < manifest.initial_loss
    assert manifest.peak_vram_mb > 0
    assert manifest.manifest_sha256 is not None
    assert len(manifest.manifest_sha256) == 64

    # Check manifest written to disk
    manifest_file = temp_candidate_dir / "candidate-test-01" / "training_run_manifest.json"
    assert manifest_file.exists()


def test_qlora_empty_dataset_rejection(temp_candidate_dir: Path):
    """Reject training when dataset has 0 samples."""
    config = QLoRAConfig(max_steps=5)
    trainer = QLoRATrainer(config=config, output_dir=temp_candidate_dir)
    with pytest.raises(QLoRAError, match="Training dataset is empty"):
        trainer.train(dataset_samples=[])


# ============================================================================
# Category C: Checkpointing & Resume Tests
# ============================================================================

def test_checkpoint_save_and_resume(
    temp_candidate_dir: Path,
    sample_dataset: list[dict],
):
    """Verify checkpoint saving at step N and resuming training state."""
    config = QLoRAConfig(max_steps=10, save_steps=5)
    trainer = QLoRATrainer(
        config=config,
        output_dir=temp_candidate_dir,
        candidate_id="candidate-ckpt-test",
    )

    # Train first 5 steps and save checkpoint
    trainer.train(dataset_samples=sample_dataset)

    ckpt_5_dir = temp_candidate_dir / "candidate-ckpt-test" / "checkpoint-5"
    assert ckpt_5_dir.exists()
    assert (ckpt_5_dir / "adapter_config.json").exists()
    assert (ckpt_5_dir / "trainer_state.json").exists()
    assert (ckpt_5_dir / "adapter_model.bin").exists()

    # Create new trainer and resume from step 5
    config_resume = QLoRAConfig(max_steps=15)
    resume_trainer = QLoRATrainer(
        config=config_resume,
        output_dir=temp_candidate_dir,
        candidate_id="candidate-ckpt-test",
    )
    resumed_step = resume_trainer.resume_from_checkpoint(ckpt_5_dir)
    assert resumed_step == 5
    assert resume_trainer.is_resumed is True
    assert resume_trainer.current_step == 5

    # Continue training from step 5 to 15
    manifest_resumed = resume_trainer.train(dataset_samples=sample_dataset)
    assert manifest_resumed.status == "COMPLETED"
    assert resume_trainer.current_step == 15


def test_corrupted_checkpoint_rejection(temp_candidate_dir: Path):
    """Reject resume from corrupted or incomplete checkpoint directory."""
    corrupt_dir = temp_candidate_dir / "corrupt-ckpt"
    corrupt_dir.mkdir(parents=True, exist_ok=True)
    # Missing required adapter_model.bin and trainer_state.json
    with open(corrupt_dir / "adapter_config.json", "w") as f:
        f.write("{}")

    trainer = QLoRATrainer(config=QLoRAConfig(), output_dir=temp_candidate_dir)
    with pytest.raises(CheckpointCorruptionError, match="missing required files"):
        trainer.resume_from_checkpoint(corrupt_dir)


def test_system_vram_telemetry_snapshot():
    """Verify VRAM telemetry probe executes cleanly and returns valid schema."""
    snap = get_system_vram_telemetry()
    assert isinstance(snap, VRAMSnapshot)
    assert snap.system_ram_total_gb > 0
    assert snap.system_ram_used_gb >= 0
