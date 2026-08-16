"""Unit tests for Web QLoRA Training Pipeline and Quality Gate (Story 22.3)."""

from pathlib import Path
import pytest

from nova.training.adapter_registry import CandidateAdapterRegistry, CandidateStatus
from nova.training.web_curator import (
    CuratedWebDataset,
    CuratedWebSample,
    WebCuratorConfig,
    WebDatasetCurator,
)
from nova.training.web_trainer import (
    WebQLoRATrainingPipeline,
    WebTrainingConfig,
    WebTrainingReport,
)


@pytest.fixture
def sample_web_dataset(tmp_path: Path) -> CuratedWebDataset:
    curator = WebDatasetCurator(
        config=WebCuratorConfig(min_tokens=4, min_entropy=1.5)
    )
    topics = [
        "Attention mechanisms", "LoRA adapters", "Quantization", "Gradient checkpointing",
        "RMSNorm", "SwiGLU activation", "RoPE positional embeddings", "Paged optimizers",
    ]
    samples = [
        CuratedWebSample(
            prompt=f"Explain the technical mechanisms and operational principles of {topic}.",
            completion=f"The architecture and functional implementation of {topic} involves specialized mathematical operations.",
        )
        for topic in topics
    ]
    return curator.curate(web_samples=samples)


def test_web_trainer_successful_run(tmp_path: Path, sample_web_dataset: CuratedWebDataset):
    """TC-22.3.01 & TC-22.3.04: Executes fine-tuning, evaluates against benchmark, and registers adapter."""
    candidates_dir = tmp_path / "candidates"
    registry = CandidateAdapterRegistry(base_dir=candidates_dir)

    pipeline = WebQLoRATrainingPipeline(
        config=WebTrainingConfig(
            max_steps=10,
            output_dir=str(candidates_dir),
            min_benchmark_score=0.60,
        ),
        registry=registry,
    )

    report = pipeline.train(sample_web_dataset, candidate_name="candidate_web_test_01")

    assert report.status == "completed"
    assert report.total_steps == 10
    assert report.final_loss < report.initial_loss
    assert report.loss_reduction_pct > 0.0
    assert report.peak_vram_mb < 4000.0
    assert report.benchmark_passed is True
    assert report.benchmark_score >= 0.60
    assert Path(report.adapter_path).exists()

    # Verify adapter registration
    candidate = registry.get_candidate("candidate_web_test_01")
    assert candidate is not None
    assert candidate.candidate_id == "candidate_web_test_01"


def test_web_trainer_empty_dataset_error(tmp_path: Path):
    """TC-22.3.06: Gracefully fails on empty dataset without uncaught exception."""
    candidates_dir = tmp_path / "candidates"
    empty_dataset = CuratedWebDataset()

    pipeline = WebQLoRATrainingPipeline(
        config=WebTrainingConfig(output_dir=str(candidates_dir)),
        registry=CandidateAdapterRegistry(base_dir=candidates_dir),
    )

    report = pipeline.train(empty_dataset)
    assert report.status == "failed"
    assert "zero training samples" in report.error_message.lower()


def test_web_trainer_guardrail_memory_bounds(tmp_path: Path, sample_web_dataset: CuratedWebDataset):
    """TC-22.3.02: Enforces VRAM bounds and records telemetry."""
    candidates_dir = tmp_path / "candidates"
    pipeline = WebQLoRATrainingPipeline(
        config=WebTrainingConfig(
            max_steps=5,
            output_dir=str(candidates_dir),
            max_vram_gb=4.0,
        )
    )

    report = pipeline.train(sample_web_dataset)
    assert report.peak_vram_mb <= 4096.0
