"""Unit tests for 4-bit DPO Fine-Tuning Pipeline & Bradley-Terry Loss."""

from pathlib import Path
import pytest

from nova.training.dpo_trainer import DPOTrainer, compute_dpo_loss, sigmoid
from nova.training.models import DPOPreferencePair, DPOTrainingConfig


def test_sigmoid_numerical_stability():
    """Test sigmoid calculation with positive and negative inputs."""
    assert sigmoid(0.0) == 0.5
    assert sigmoid(10.0) > 0.99
    assert sigmoid(-10.0) < 0.01


def test_compute_dpo_loss_formula():
    """Test Bradley-Terry loss computation."""
    # When policy assigns higher probability to chosen than rejected, loss should be low and margin positive
    loss, chosen_rew, rej_rew, margin, kl = compute_dpo_loss(
        policy_chosen_logprob=-0.5,
        policy_rejected_logprob=-2.5,
        ref_chosen_logprob=-1.0,
        ref_rejected_logprob=-1.0,
        beta=0.1,
    )
    assert margin > 0.0
    assert chosen_rew > rej_rew
    assert loss > 0.0


def test_dpo_trainer_vram_estimation():
    """Test that estimated VRAM complies with RTX 3050 hardware guardrails (< 4.0 GB)."""
    trainer = DPOTrainer(config=DPOTrainingConfig(max_vram_gb=4.0))
    est = trainer.estimate_vram_gb()
    assert est <= 4.0
    assert est > 1.0


def test_dpo_trainer_train_and_export(tmp_path: Path):
    """Test running DPO training loop on preference pairs and exporting adapter artifacts."""
    pairs = [
        DPOPreferencePair(prompt="Explain gravity", chosen="Gravity is a curvature of spacetime.", rejected="Gravity is magnets."),
        DPOPreferencePair(prompt="What is H2O?", chosen="Water", rejected="Hydrogen peroxide"),
    ]
    config = DPOTrainingConfig(
        output_dir=str(tmp_path),
        epochs=2,
        beta=0.1,
    )
    trainer = DPOTrainer(config=config, output_dir=tmp_path)
    metrics = trainer.train(pairs)

    assert len(metrics) == 4  # 2 pairs * 2 epochs
    assert metrics[-1].step == 4
    assert metrics[-1].epoch == 2
    assert metrics[-1].loss >= 0.0

    out_dir, adapter_cfg = trainer.export_adapter("dpo_candidate_v1")
    assert (out_dir / "adapter_config.json").exists()
    assert (out_dir / "adapter_model.safetensors").exists()
    assert (out_dir / "training_metrics.json").exists()
    assert adapter_cfg["candidate_id"] == "dpo_candidate_v1"
