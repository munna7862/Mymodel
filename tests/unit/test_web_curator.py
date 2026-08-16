"""Unit tests for Web Dataset Curator, Deduplicator and Manifest Generator (Story 22.2)."""

import json
from pathlib import Path
import pytest

from nova.training.synthesis import QAPair, SynthesisPerspective
from nova.training.web_curator import (
    CuratedWebDataset,
    CuratedWebSample,
    WebCuratorConfig,
    WebDatasetCurator,
    WebSampleSource,
)


def test_shannon_entropy_calculation():
    """TC-22.2.01: Shannon entropy scoring differentiates repetitive vs rich content."""
    curator = WebDatasetCurator()
    repetitive_text = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    rich_text = "Project NOVA executes 4-bit QLoRA training on GPU hardware with cryptographic manifests."

    low_entropy = curator.calculate_shannon_entropy(repetitive_text)
    high_entropy = curator.calculate_shannon_entropy(rich_text)

    assert low_entropy < 1.0
    assert high_entropy > 3.5


def test_filter_quality_and_entropy():
    """TC-22.2.01: Filters out low-entropy and out-of-bound length samples."""
    curator = WebDatasetCurator(
        config=WebCuratorConfig(min_tokens=5, max_tokens=100, min_entropy=2.5)
    )

    good_sample = CuratedWebSample(
        prompt="Explain the architecture of deep neural networks.",
        completion="Deep neural networks consist of layered artificial neurons performing nonlinear transformations.",
    )
    spam_sample = CuratedWebSample(
        prompt="Spam question",
        completion="aaaaa aaaaa aaaaa aaaaa aaaaa aaaaa aaaaa",
    )
    too_short_sample = CuratedWebSample(
        prompt="Hi",
        completion="Ok",
    )

    filtered = curator.filter_quality_and_entropy([good_sample, spam_sample, too_short_sample])
    assert len(filtered) == 1
    assert filtered[0].prompt == good_sample.prompt


def test_deduplication_exact_and_near_duplicates():
    """TC-22.2.02: Deduplicates identical and highly similar samples."""
    curator = WebDatasetCurator(
        config=WebCuratorConfig(dedup_similarity_threshold=0.80)
    )

    s1 = CuratedWebSample(
        prompt="How does QLoRA work in parameter efficient fine-tuning?",
        completion="QLoRA quantizes model parameters to 4-bit NormalFloat while training low-rank adapter matrices.",
    )
    s2 = CuratedWebSample(
        prompt="How does QLoRA work in parameter efficient fine-tuning?",
        completion="QLoRA quantizes model parameters to 4-bit NormalFloat while training low-rank adapter matrices.",
    )
    s3 = CuratedWebSample(
        prompt="How does QLoRA work in parameter efficient fine tuning algorithms?",
        completion="QLoRA quantizes model parameters to 4-bit NormalFloat while training low-rank adapter matrices.",
    )
    s4 = CuratedWebSample(
        prompt="What is SQLite memory storage in autonomous agents?",
        completion="SQLite memory store persists agent experiences, reflections, and scraped web documents atomically.",
    )

    retained, duplicates = curator.deduplicate([s1, s2, s3, s4])
    assert len(retained) == 2
    assert len(duplicates) == 2
    prompts_retained = {s.prompt for s in retained}
    assert "What is SQLite memory storage in autonomous agents?" in prompts_retained


def test_curated_dataset_partition_and_manifest(tmp_path: Path):
    """TC-22.2.04: Partitions dataset deterministically and writes cryptographic manifest."""
    curator = WebDatasetCurator(
        config=WebCuratorConfig(
            min_tokens=4,
            min_entropy=1.5,
            dedup_similarity_threshold=0.95,
            train_ratio=0.80,
            val_ratio=0.10,
            test_ratio=0.10,
            seed=42,
        )
    )

    topics = [
        "Convolutional Networks", "Recurrent Networks", "Transformer Attention", "Reinforcement Learning",
        "Gradient Descent", "Backpropagation Algorithm", "Batch Normalization", "Layer Normalization",
        "Dropout Regularization", "Weight Decay", "AdamW Optimizer", "Cosine Annealing",
        "Quantization Techniques", "LoRA Adapters", "FlashAttention", "KV Caching",
        "Direct Preference Optimization", "Proximal Policy Optimization", "Contrastive Learning", "Self Supervised Learning"
    ]

    samples = [
        CuratedWebSample(
            prompt=f"Explain the technical mechanisms and operational principles of {topic}.",
            completion=f"The architecture and functional implementation of {topic} involves specialized mathematical operations.",
            domain="deep_learning",
        )
        for topic in topics
    ]

    dataset = curator.curate(web_samples=samples)

    assert len(dataset.train) == 16
    assert len(dataset.validation) == 2
    assert len(dataset.test) == 2
    assert dataset.manifest.total_samples == 20
    assert dataset.manifest.web_synthetic_count == 20
    assert dataset.manifest.web_ratio == 1.0
    assert dataset.manifest.dataset_checksum != ""

    # Serialization test
    output_file = tmp_path / "web_curated_dataset.json"
    saved_path = dataset.save_to_json(output_file)
    assert saved_path.exists()

    loaded = CuratedWebDataset.load_from_json(saved_path)
    assert len(loaded.train) == 16
    assert loaded.manifest.dataset_checksum == dataset.manifest.dataset_checksum
