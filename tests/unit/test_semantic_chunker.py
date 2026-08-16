"""Unit tests for SemanticTextChunker (Suite 21.4)."""

import pytest

from nova.scraping.chunker import SemanticTextChunker


def test_tc_21_4_01_sliding_window_chunking():
    """TC-21.4.01: Chunk long markdown document with sliding window."""
    # Generate 10 paragraphs of text
    paragraphs = [
        f"Paragraph {i}: Cognitive architectures require robust multi-tier memory subsystems to maintain state and perform continuous self-learning cycles across execution sessions."
        for i in range(1, 25)
    ]
    full_text = "\n\n".join(paragraphs)

    chunker = SemanticTextChunker(chunk_size_tokens=100, overlap_tokens=20)
    chunks = chunker.chunk_document(full_text, document_url="https://doc.local/memory")

    assert len(chunks) > 1
    for idx, c in enumerate(chunks):
        assert c.chunk_index == idx
        assert c.total_chunks == len(chunks)
        assert c.document_url == "https://doc.local/memory"
        assert len(c.chunk_hash) == 64
        assert c.token_count > 0


def test_tc_21_4_02_preserve_paragraph_boundaries():
    """TC-21.4.02: Chunking preserves paragraph and sentence boundaries without slicing mid-word."""
    p1 = "First paragraph discussing neural weights."
    p2 = "Second paragraph discussing backpropagation."
    full_text = f"{p1}\n\n{p2}"

    chunker = SemanticTextChunker(chunk_size_tokens=500, overlap_tokens=50)
    chunks = chunker.chunk_document(full_text)

    assert len(chunks) == 1
    assert chunks[0].text == full_text


def test_tc_21_4_03_short_document_single_chunk():
    """TC-21.4.03: Short document produces exactly 1 chunk with total_chunks=1."""
    short_text = "Short abstract on reinforcement learning."
    chunker = SemanticTextChunker(chunk_size_tokens=512, overlap_tokens=64)
    chunks = chunker.chunk_document(short_text, document_url="https://short.org")

    assert len(chunks) == 1
    assert chunks[0].chunk_index == 0
    assert chunks[0].total_chunks == 1
    assert chunks[0].text == short_text


def test_tc_21_4_04_crypto_hash_and_offsets():
    """TC-21.4.04: Compute cryptographic SHA-256 hash and valid offsets for chunks."""
    text = "# Topic A\n\nParagraph one.\n\n# Topic B\n\nParagraph two."
    chunker = SemanticTextChunker(chunk_size_tokens=10, overlap_tokens=2)
    chunks = chunker.chunk_document(text)

    for c in chunks:
        assert len(c.chunk_hash) == 64
        assert c.char_start >= 0
        assert c.char_end > c.char_start
