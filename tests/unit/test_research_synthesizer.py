"""Unit tests for Multi-Document Research Synthesizer & Intelligence Dossier Engine (Sprint 23)."""

import hashlib
import pytest
from pathlib import Path

from nova.search.synthesizer import (
    ConsensusPoint,
    DiscrepancyItem,
    DossierSection,
    MultiDocumentResearchSynthesizer,
    ResearchDossier,
    SourceCitation,
)


@pytest.fixture
def sample_documents():
    return [
        {
            "url": "https://arxiv.org/abs/2306.00978",
            "title": "AWQ: Activation-aware Weight Quantization for LLM Compression",
            "text": "AWQ protects salient weights by observing activations rather than weights alone. It enables true 4-bit execution with zero perplexity degradation across LLaMA and Mistral models.",
            "content_hash": "hash_awq_123",
        },
        {
            "url": "https://github.com/mit-han-lab/llm-awq",
            "title": "LLM-AWQ Official Code Repository",
            "text": "LLM-AWQ is an open source library implementing 4-bit activation-aware weight quantization. However, deployment requires specific CUDA kernels or vLLM integration.",
            "content_hash": "hash_git_456",
        },
        {
            "url": "https://huggingface.co/blog/awq-integration",
            "title": "Hugging Face AWQ Integration Guide",
            "text": "Hugging Face Transformers natively supports AWQ 4-bit quantized checkpoints for fast, low-memory inference on edge hardware.",
            "content_hash": "hash_hf_789",
        },
    ]


def test_synthesizer_source_citations(sample_documents):
    """TC-23.3.01: Source citation generation with cryptographic hashes and domain extraction."""
    synthesizer = MultiDocumentResearchSynthesizer()
    citations = synthesizer.build_source_citations(sample_documents)

    assert len(citations) == 3
    assert citations[0].index == 1
    assert citations[0].url == "https://arxiv.org/abs/2306.00978"
    assert citations[0].domain == "arxiv.org"
    assert citations[0].content_hash == "hash_awq_123"

    assert citations[1].index == 2
    assert citations[1].domain == "github.com"


def test_synthesizer_dossier_synthesis(sample_documents):
    """TC-23.3.01 & TC-23.3.02: Synthesis of research dossier with footnote citation markers."""
    synthesizer = MultiDocumentResearchSynthesizer()
    query = "4-bit quantization with AWQ"
    dossier = synthesizer.synthesize(query=query, documents=sample_documents)

    assert dossier.query == query
    assert len(dossier.sources) == 3
    assert "[^1]" in dossier.executive_summary or len(dossier.sections) > 0
    assert len(dossier.consensus_points) > 0

    markdown = dossier.to_markdown()
    assert "# Research Dossier: 4-Bit Quantization With Awq" in markdown
    assert "## 1. Executive Summary" in markdown
    assert "## 5. Source Attribution & Cryptographic Footnotes" in markdown
    assert "[^1]: https://arxiv.org/abs/2306.00978" in markdown


def test_synthesizer_discrepancy_and_consensus_detection(sample_documents):
    """TC-23.3.03 & TC-23.3.04: Detect consensus points and discrepancy indicators."""
    synthesizer = MultiDocumentResearchSynthesizer()
    query = "AWQ Quantization"
    dossier = synthesizer.synthesize(query=query, documents=sample_documents)

    # Consensus detection across common terms
    assert len(dossier.consensus_points) >= 1
    cp = dossier.consensus_points[0]
    assert cp.confidence > 0.8
    assert len(cp.supporting_urls) >= 2

    # Discrepancy detection (triggered by 'however' keyword in second document)
    assert len(dossier.discrepancies) >= 1
    disc = dossier.discrepancies[0]
    assert disc.source_a_index == 1
    assert disc.source_b_index == 2


def test_synthesizer_save_dossier_to_disk(tmp_path, sample_documents):
    """TC-23.3.05: Serialize research dossier to Markdown file in target directory."""
    dossiers_dir = tmp_path / "dossiers"
    synthesizer = MultiDocumentResearchSynthesizer(output_dir=str(dossiers_dir))

    dossier = synthesizer.synthesize(query="edge llm deployment", documents=sample_documents)
    saved_path = synthesizer.save_dossier(dossier)

    assert saved_path.exists()
    assert saved_path.suffix == ".md"
    content = saved_path.read_text(encoding="utf-8")
    assert "Dossier ID" in content
    assert "arxiv.org" in content


def test_synthesizer_empty_documents():
    """TC-23.3.06: Handle empty documents list gracefully without crash."""
    synthesizer = MultiDocumentResearchSynthesizer()
    dossier = synthesizer.synthesize(query="nonexistent topic", documents=[])

    assert len(dossier.sources) == 0
    assert "No external documents" in dossier.executive_summary
    markdown = dossier.to_markdown()
    assert "## 1. Executive Summary" in markdown
