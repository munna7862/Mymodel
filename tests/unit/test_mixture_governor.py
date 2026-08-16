"""Unit tests for Mixture Governor and Anti-Catastrophic Forgetting Ratios (Story 22.2)."""

import pytest

from nova.training.web_curator import (
    CuratedWebSample,
    WebCuratorConfig,
    WebDatasetCurator,
    WebSampleSource,
)


def test_mixture_governor_enforces_40_percent_web_cap():
    """TC-22.2.03: Enforces web data cap (<= 40%) against organic user memories (>= 60%)."""
    curator = WebDatasetCurator(
        config=WebCuratorConfig(max_web_ratio=0.40)
    )

    # 10 organic memories
    organic_memories = [
        CuratedWebSample(
            prompt=f"User organic memory query {i}",
            completion=f"Personalized assistant response {i}",
            source_type=WebSampleSource.ORGANIC_MEMORY,
            domain="memory",
        )
        for i in range(10)
    ]

    # 20 web synthetic samples (excess)
    web_synthetic = [
        CuratedWebSample(
            prompt=f"Web synthetic technical question {i}",
            completion=f"Detailed technical documentation answer {i}",
            source_type=WebSampleSource.WEB_SYNTHETIC,
            domain="web",
        )
        for i in range(20)
    ]

    governed, report = curator.govern_mixture(web_samples=web_synthetic, memory_samples=organic_memories)

    # For 10 organic memories and max_web_ratio 0.40:
    # W / (10 + W) <= 0.40  ==>  W <= 10 * 0.40 / 0.60 = 6.66  ==>  W = 6
    # Total = 10 + 6 = 16 samples. Ratio = 6 / 16 = 0.375 <= 0.40
    assert report["memory_count"] == 10
    assert report["web_count"] == 6
    assert report["web_pruned"] == 14
    assert report["web_ratio"] <= 0.40
    assert report["cap_enforced"] is True
    assert len(governed) == 16


def test_mixture_governor_with_zero_memories():
    """TC-22.2.05: Allows training with pure web synthetic data when organic memory is empty."""
    curator = WebDatasetCurator(config=WebCuratorConfig(max_web_ratio=0.40))
    web_samples = [
        CuratedWebSample(
            prompt=f"Web query {i}",
            completion=f"Web answer {i}",
            source_type=WebSampleSource.WEB_SYNTHETIC,
        )
        for i in range(5)
    ]

    governed, report = curator.govern_mixture(web_samples=web_samples, memory_samples=[])
    assert len(governed) == 5
    assert report["web_count"] == 5
    assert report["memory_count"] == 0
    assert report["web_ratio"] == 1.0


def test_mixture_governor_within_budget():
    """TC-22.2.03: Does not prune web samples when within allowed ratio budget."""
    curator = WebDatasetCurator(config=WebCuratorConfig(max_web_ratio=0.40))
    memories = [
        CuratedWebSample(
            prompt=f"Memory {i}",
            completion=f"Response {i}",
            source_type=WebSampleSource.ORGANIC_MEMORY,
        )
        for i in range(10)
    ]
    web_samples = [
        CuratedWebSample(
            prompt=f"Web query {i}",
            completion=f"Web answer {i}",
            source_type=WebSampleSource.WEB_SYNTHETIC,
        )
        for i in range(3)
    ]

    governed, report = curator.govern_mixture(web_samples=web_samples, memory_samples=memories)
    assert len(governed) == 13
    assert report["web_pruned"] == 0
    assert report["cap_enforced"] is False
