"""Semantic Sliding-Window Text Chunker for Nova Web Documents."""

from __future__ import annotations

import hashlib
import re
import uuid
from typing import Any, Dict, List, Optional

from nova.scraping.schemas import DocumentChunk


class SemanticTextChunker:
    """Partitions long documents into semantically coherent overlapping chunks."""

    def __init__(
        self,
        chunk_size_tokens: int = 512,
        overlap_tokens: int = 64,
    ):
        if chunk_size_tokens <= 0:
            raise ValueError("chunk_size_tokens must be positive.")
        if overlap_tokens < 0 or overlap_tokens >= chunk_size_tokens:
            raise ValueError("overlap_tokens must be non-negative and strictly less than chunk_size_tokens.")

        self.chunk_size_tokens = chunk_size_tokens
        self.overlap_tokens = overlap_tokens

    def estimate_tokens(self, text: str) -> int:
        """Estimate token count based on whitespace and punctuation splitting."""
        if not text:
            return 0
        words = text.split()
        # Common rule of thumb: ~1.3 tokens per whitespace word in English / Markdown
        return max(1, int(len(words) * 1.3))

    def chunk_document(
        self,
        text: str,
        document_url: str = "",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> List[DocumentChunk]:
        """Split text into overlapping semantic chunks respecting paragraph and sentence boundaries."""
        if not text or not text.strip():
            return []

        doc_meta = metadata or {}
        normalized = text.strip()
        total_tokens = self.estimate_tokens(normalized)

        # If document fits within a single chunk
        if total_tokens <= self.chunk_size_tokens:
            c_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
            return [
                DocumentChunk(
                    chunk_id=str(uuid.uuid4()),
                    document_url=document_url,
                    chunk_index=0,
                    total_chunks=1,
                    text=normalized,
                    token_count=total_tokens,
                    char_start=0,
                    char_end=len(normalized),
                    chunk_hash=c_hash,
                    metadata=doc_meta,
                )
            ]

        # Break text into atomic semantic blocks (paragraphs or headings)
        raw_blocks = re.split(r"(\n\n+|\n(?=#[^#]))", normalized)
        blocks: List[str] = []
        for b in raw_blocks:
            if b.strip():
                blocks.append(b.strip())

        # If individual block exceeds chunk size, split by sentences
        fine_blocks: List[str] = []
        for b in blocks:
            if self.estimate_tokens(b) > self.chunk_size_tokens:
                sentences = re.split(r"(?<=[.!?])\s+", b)
                for s in sentences:
                    if s.strip():
                        fine_blocks.append(s.strip())
            else:
                fine_blocks.append(b)

        # Assemble sliding window chunks
        chunks_data: List[Tuple[str, int, int]] = []
        current_blocks: List[str] = []
        current_tokens = 0

        for block in fine_blocks:
            b_tokens = self.estimate_tokens(block)

            if current_tokens + b_tokens > self.chunk_size_tokens and current_blocks:
                # Flush current chunk
                chunk_text = "\n\n".join(current_blocks)
                chunks_data.append(chunk_text)

                # Keep overlap blocks from the tail
                overlap_accum: List[str] = []
                overlap_tokens_count = 0
                for prev_b in reversed(current_blocks):
                    prev_tokens = self.estimate_tokens(prev_b)
                    if overlap_tokens_count + prev_tokens <= self.overlap_tokens or not overlap_accum:
                        overlap_accum.insert(0, prev_b)
                        overlap_tokens_count += prev_tokens
                    else:
                        break

                current_blocks = overlap_accum
                current_tokens = overlap_tokens_count

            current_blocks.append(block)
            current_tokens += b_tokens

        if current_blocks:
            chunk_text = "\n\n".join(current_blocks)
            chunks_data.append(chunk_text)

        total_chunks = len(chunks_data)
        document_chunks: List[DocumentChunk] = []

        # Find character offsets and instantiate DocumentChunk models
        search_start = 0
        for idx, c_text in enumerate(chunks_data):
            c_len = len(c_text)
            char_start = normalized.find(c_text[:min(50, c_len)], search_start)
            if char_start == -1:
                char_start = search_start
            char_end = char_start + c_len
            search_start = max(0, char_start + 1)

            c_hash = hashlib.sha256(c_text.encode("utf-8")).hexdigest()
            t_count = self.estimate_tokens(c_text)

            chunk_obj = DocumentChunk(
                chunk_id=str(uuid.uuid4()),
                document_url=document_url,
                chunk_index=idx,
                total_chunks=total_chunks,
                text=c_text,
                token_count=t_count,
                char_start=char_start,
                char_end=char_end,
                chunk_hash=c_hash,
                metadata={**doc_meta, "chunk_position": f"{idx + 1}/{total_chunks}"},
            )
            document_chunks.append(chunk_obj)

        return document_chunks
