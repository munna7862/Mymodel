"""Unit tests for Instruction-Tuning Q&A Synthesizer and Factual Alignment Validator (Story 22.1)."""

import pytest
from unittest.mock import AsyncMock, MagicMock

from nova.model.mock import MockProvider
from nova.scraping.schemas import DocumentChunk
from nova.training.synthesis import (
    FactualAlignmentValidator,
    InstructionPairSynthesizer,
    QAPair,
    SynthesisConfig,
    SynthesisPerspective,
)


def test_factual_alignment_validator_high_overlap():
    """TC-22.1.04: Validates factual grounding between answer and source context."""
    source_context = (
        "Project NOVA utilizes 4-bit NF4 QLoRA quantization to fine-tune 3B parameter models "
        "on local NVIDIA RTX 3050 GPUs within a 4.0 GB VRAM hardware budget."
    )
    qa = QAPair(
        question="How does NOVA fine-tune models on local GPUs?",
        answer="NOVA applies 4-bit NF4 QLoRA quantization on local NVIDIA RTX 3050 GPUs under 4.0 GB VRAM.",
    )

    is_aligned, score = FactualAlignmentValidator.validate(source_context, qa, min_score=0.35)
    assert is_aligned is True
    assert score > 0.50


def test_factual_alignment_validator_hallucination_rejection():
    """TC-22.1.05: Flags and rejects hallucinated answers with zero context overlap."""
    source_context = "The quick brown fox jumps over the lazy dog in the sunny park."
    qa = QAPair(
        question="What is the capital of France?",
        answer="Paris is the bustling capital city of France located along the Seine River.",
    )

    is_aligned, score = FactualAlignmentValidator.validate(source_context, qa, min_score=0.35)
    assert is_aligned is False
    assert score < 0.20


def test_chatml_formatting():
    """TC-22.1.03: Verify ChatML standard formatting."""
    q = "Explain QLoRA."
    a = "QLoRA quantizes base model weights to 4-bit precision while injecting trainable adapter matrices."
    formatted = InstructionPairSynthesizer.format_chatml(q, a)

    assert "<|im_start|>user\nExplain QLoRA.<|im_end|>" in formatted
    assert "<|im_start|>assistant\nQLoRA quantizes base model weights" in formatted


def test_chatml_formatting_with_system_prompt():
    """TC-22.1.03: Verify ChatML formatting with system prompt."""
    q = "What is NOVA?"
    a = "NOVA is an autonomous research AI."
    sys = "You are a research scientist."
    formatted = InstructionPairSynthesizer.format_chatml(q, a, system_prompt=sys)

    assert "<|im_start|>system\nYou are a research scientist.<|im_end|>" in formatted
    assert "<|im_start|>user\nWhat is NOVA?<|im_end|>" in formatted


@pytest.mark.asyncio
async def test_synthesizer_from_chunk_mock_provider():
    """TC-22.1.01 & TC-22.1.02: Synthesizes multi-perspective pairs from a document chunk."""
    chunk = DocumentChunk(
        document_url="https://arxiv.org/abs/2305.14314",
        chunk_index=0,
        total_chunks=1,
        text=(
            "QLoRA introduces 4-bit NormalFloat (NF4) data type, Double Quantization, and Paged Optimizers "
            "to reduce the memory footprint of fine-tuning large language models without degrading performance."
        ),
        token_count=35,
        char_start=0,
        char_end=175,
    )

    synthesizer = InstructionPairSynthesizer(
        provider=MockProvider(model_name="mock-dolphin-3b"),
        config=SynthesisConfig(
            perspectives=[
                SynthesisPerspective.CONCEPTUAL,
                SynthesisPerspective.PROCEDURAL_CODE,
                SynthesisPerspective.COMPARATIVE_ANALYTICAL,
                SynthesisPerspective.EDGE_CASE,
            ]
        ),
    )

    pairs = await synthesizer.synthesize_from_chunk(chunk)
    assert len(pairs) == 4
    perspectives_found = {p.perspective for p in pairs}
    assert perspectives_found == {
        SynthesisPerspective.CONCEPTUAL,
        SynthesisPerspective.PROCEDURAL_CODE,
        SynthesisPerspective.COMPARATIVE_ANALYTICAL,
        SynthesisPerspective.EDGE_CASE,
    }
    for p in pairs:
        assert p.is_aligned is True
        assert p.factual_score >= 0.35
        assert "<|im_start|>user" in p.chatml_text
        assert p.chunk_id == chunk.chunk_id


@pytest.mark.asyncio
async def test_synthesizer_short_chunk_skipped():
    """TC-22.1.07: Safely skips chunks below minimum token threshold."""
    synthesizer = InstructionPairSynthesizer(
        config=SynthesisConfig(min_chunk_tokens=20)
    )
    pairs = await synthesizer.synthesize_from_chunk("Too short chunk text.")
    assert len(pairs) == 0


@pytest.mark.asyncio
async def test_synthesizer_batch_chunks():
    """TC-22.1.02: Batch synthesis from multiple document chunks."""
    chunks = [
        DocumentChunk(
            document_url="https://example.com/doc1",
            chunk_index=0,
            total_chunks=1,
            text="Autonomous agents navigate complex cognitive environments using memory stores and reflection loops.",
            token_count=30,
            char_start=0,
            char_end=120,
        ),
        DocumentChunk(
            document_url="https://example.com/doc2",
            chunk_index=0,
            total_chunks=1,
            text="Vector search retrieves semantic neighbors through cosine similarity calculations on dense embeddings.",
            token_count=30,
            char_start=0,
            char_end=120,
        ),
    ]

    synthesizer = InstructionPairSynthesizer(
        config=SynthesisConfig(
            min_chunk_tokens=10,
            perspectives=[SynthesisPerspective.CONCEPTUAL],
        )
    )
    pairs = await synthesizer.synthesize_from_chunks(chunks)
    assert len(pairs) == 2
    assert pairs[0].source_url == "https://example.com/doc1"
    assert pairs[1].source_url == "https://example.com/doc2"
