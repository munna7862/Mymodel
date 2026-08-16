"""Local Instruction-Tuning Q&A Synthesizer from Web Semantic Chunks.

Generates multi-perspective instruction-completion pairs in ChatML format
using local LLM providers with source-aligned factual verification.
"""

from __future__ import annotations

import enum
import hashlib
import json
import math
import re
import uuid
from typing import Any, Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, Field, field_validator

from nova.model.mock import MockProvider
from nova.model.provider import ModelProvider
from nova.scraping.schemas import DocumentChunk


# ============================================================================
# Enums and Domain Schemas
# ============================================================================

class SynthesisPerspective(str, enum.Enum):
    """Perspective or cognitive lens applied during instruction synthesis."""
    CONCEPTUAL = "conceptual"
    PROCEDURAL_CODE = "procedural_code"
    COMPARATIVE_ANALYTICAL = "comparative_analytical"
    EDGE_CASE = "edge_case"


class SynthesisConfig(BaseModel):
    """Configuration parameters for the instruction-tuning synthesis engine."""
    model_name: str = Field(default="cognitivecomputations/Dolphin3.0-Qwen2.5-3b")
    perspectives: List[SynthesisPerspective] = Field(
        default_factory=lambda: [
            SynthesisPerspective.CONCEPTUAL,
            SynthesisPerspective.PROCEDURAL_CODE,
            SynthesisPerspective.COMPARATIVE_ANALYTICAL,
            SynthesisPerspective.EDGE_CASE,
        ]
    )
    min_chunk_tokens: int = Field(default=20, ge=5, description="Minimum tokens required for synthesis")
    max_chunk_tokens: int = Field(default=2048, ge=50, description="Maximum tokens ingested per chunk")
    min_answer_words: int = Field(default=5, ge=2, description="Minimum words in a synthesized answer")
    min_factual_score: float = Field(default=0.35, ge=0.0, le=1.0, description="Minimum factual alignment score")
    temperature: float = Field(default=0.3, ge=0.0, le=1.5)
    chat_template: str = Field(default="chatml", description="Chat template format")
    system_prompt: str = Field(
        default="You are NOVA, a precise, factual AI research scientist. Synthesize grounded knowledge without hallucination."
    )


class QAPair(BaseModel):
    """Synthesized instruction-response pair grounded in a source document chunk."""
    pair_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    chunk_id: str = Field(default="")
    source_url: str = Field(default="")
    perspective: SynthesisPerspective = Field(default=SynthesisPerspective.CONCEPTUAL)
    question: str = Field(..., min_length=5)
    answer: str = Field(..., min_length=10)
    chatml_text: str = Field(default="")
    factual_score: float = Field(default=1.0, ge=0.0, le=1.0)
    is_aligned: bool = Field(default=True)
    token_count: int = Field(default=0)
    pair_hash: str = Field(default="")
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        if not self.chatml_text and self.question and self.answer:
            self.chatml_text = (
                f"<|im_start|>user\n{self.question.strip()}<|im_end|>\n"
                f"<|im_start|>assistant\n{self.answer.strip()}<|im_end|>"
            )
        if not self.pair_hash:
            content = f"{self.question}\n{self.answer}"
            self.pair_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if not self.token_count:
            # Approximate token count by word count * 1.3
            self.token_count = max(1, int(len((self.question + " " + self.answer).split()) * 1.3))


# ============================================================================
# Factual Alignment Validator
# ============================================================================

class FactualAlignmentValidator:
    """Verifies factual grounding of generated Q&A pairs against source context."""

    _STOPWORDS: Set[str] = {
        "the", "a", "an", "is", "are", "was", "were", "and", "or", "in", "on", "at",
        "of", "to", "for", "with", "by", "from", "as", "about", "that", "this", "it",
        "what", "how", "why", "which", "where", "when", "who", "does", "do", "can",
        "could", "should", "would", "be", "been", "being", "have", "has", "had", "will"
    }

    @classmethod
    def _extract_content_words(cls, text: str) -> Set[str]:
        words = re.findall(r"[a-zA-Z0-9_\-\.]{3,}", text.lower())
        return {w for w in words if w not in cls._STOPWORDS}

    @classmethod
    def compute_alignment_score(cls, source_context: str, answer_text: str) -> float:
        """Compute content word overlap score between answer and source context."""
        source_words = cls._extract_content_words(source_context)
        answer_words = cls._extract_content_words(answer_text)

        if not answer_words:
            return 0.0
        if not source_words:
            return 0.0

        overlap = len(answer_words & source_words)
        return min(1.0, overlap / len(answer_words))

    @classmethod
    def validate(cls, source_context: str, qa_pair: QAPair, min_score: float = 0.35) -> Tuple[bool, float]:
        """Validate whether the QA pair is factually grounded in source context."""
        score = cls.compute_alignment_score(source_context, qa_pair.answer)
        is_aligned = score >= min_score
        return is_aligned, score


# ============================================================================
# Instruction Pair Synthesizer
# ============================================================================

class InstructionPairSynthesizer:
    """Automated prompt-completion generator synthesizing grounded Q&A pairs from web knowledge."""

    def __init__(
        self,
        provider: Optional[ModelProvider] = None,
        config: Optional[SynthesisConfig] = None,
    ) -> None:
        self.config = config or SynthesisConfig()
        self.provider = provider or MockProvider(model_name=self.config.model_name)
        self.validator = FactualAlignmentValidator()

    @staticmethod
    def format_chatml(question: str, answer: str, system_prompt: Optional[str] = None) -> str:
        """Format user question and assistant answer into standard ChatML format."""
        q = question.strip()
        a = answer.strip()
        if system_prompt:
            sys = system_prompt.strip()
            return f"<|im_start|>system\n{sys}<|im_end|>\n<|im_start|>user\n{q}<|im_end|>\n<|im_start|>assistant\n{a}<|im_end|>"
        return f"<|im_start|>user\n{q}<|im_end|>\n<|im_start|>assistant\n{a}<|im_end|>"

    def _build_synthesis_prompt(self, chunk_text: str, perspective: SynthesisPerspective) -> str:
        """Construct perspective-specific LLM synthesis prompt."""
        perspective_instructions = {
            SynthesisPerspective.CONCEPTUAL: (
                "Formulate a high-level conceptual question asking to explain, define, or summarize the core ideas, "
                "theories, or definitions in the text."
            ),
            SynthesisPerspective.PROCEDURAL_CODE: (
                "Formulate an actionable procedural or implementation question asking how to execute, build, code, "
                "or step-by-step apply the techniques described in the text."
            ),
            SynthesisPerspective.COMPARATIVE_ANALYTICAL: (
                "Formulate an analytical question that evaluates trade-offs, architecture choices, performance metrics, "
                "or comparisons mentioned in the text."
            ),
            SynthesisPerspective.EDGE_CASE: (
                "Formulate a deep or edge-case question exploring boundary conditions, failure modes, safety considerations, "
                "or nuances highlighted in the text."
            ),
        }

        instruction = perspective_instructions.get(
            perspective,
            "Formulate a clear and informative question based strictly on the text."
        )

        return (
            f"You are a dataset synthesis engine for training instruction models.\n\n"
            f"SOURCE CONTEXT:\n\"\"\"\n{chunk_text}\n\"\"\"\n\n"
            f"INSTRUCTIONS:\n"
            f"1. {instruction}\n"
            f"2. Answer the question thoroughly, factually, and accurately using ONLY the information in the SOURCE CONTEXT.\n"
            f"3. Do NOT hallucinate external facts or contradict the source context.\n"
            f"4. Output valid JSON in the following format:\n"
            f'{{"question": "...", "answer": "..."}}\n'
        )

    def _parse_llm_response(self, raw_response: str) -> Optional[Tuple[str, str]]:
        """Extract question and answer from LLM response safely."""
        cleaned = raw_response.strip()
        # Attempt direct JSON parsing
        try:
            # Handle markdown code blocks
            if "```json" in cleaned:
                json_str = cleaned.split("```json")[1].split("```")[0].strip()
                data = json.loads(json_str)
            elif "```" in cleaned:
                json_str = cleaned.split("```")[1].split("```")[0].strip()
                data = json.loads(json_str)
            else:
                data = json.loads(cleaned)

            if isinstance(data, dict) and "question" in data and "answer" in data:
                q = str(data["question"]).strip()
                a = str(data["answer"]).strip()
                if q and a:
                    return q, a
        except Exception:
            pass

        # Fallback: Regex extraction for Question: ... Answer: ...
        q_match = re.search(r"(?:Question|Q|User):\s*(.+?)(?=(?:Answer|A|Assistant):|$)", cleaned, re.IGNORECASE | re.DOTALL)
        a_match = re.search(r"(?:Answer|A|Assistant):\s*(.+)$", cleaned, re.IGNORECASE | re.DOTALL)

        if q_match and a_match:
            q = q_match.group(1).strip()
            a = a_match.group(1).strip()
            if q and a:
                return q, a

        return None

    def _mock_synthesis(self, chunk_text: str, perspective: SynthesisPerspective) -> Tuple[str, str]:
        """Generate deterministic synthetic Q&A for mock or offline provider environments."""
        first_line = chunk_text.strip().split("\n")[0]
        summary_snippet = first_line[:120]

        if perspective == SynthesisPerspective.CONCEPTUAL:
            q = f"What are the foundational principles and key concepts regarding {summary_snippet}?"
            a = f"Based on the source analysis: {chunk_text.strip()}"
        elif perspective == SynthesisPerspective.PROCEDURAL_CODE:
            q = f"How can we implement or apply the methodologies discussed in {summary_snippet}?"
            a = f"To apply this approach according to the documented framework: {chunk_text.strip()}"
        elif perspective == SynthesisPerspective.COMPARATIVE_ANALYTICAL:
            q = f"What are the key trade-offs, analytical insights, and architectural details in {summary_snippet}?"
            a = f"The technical analysis reveals the following parameters and mechanics: {chunk_text.strip()}"
        else:
            q = f"What boundary conditions and considerations apply to {summary_snippet}?"
            a = f"The critical boundaries and operational conditions established in the text are: {chunk_text.strip()}"

        return q, a

    async def synthesize_from_chunk(
        self,
        chunk: DocumentChunk | str,
        source_url: str = "",
        perspectives: Optional[List[SynthesisPerspective]] = None,
    ) -> List[QAPair]:
        """Synthesize instruction-tuning Q&A pairs from a single text chunk across requested perspectives."""
        if isinstance(chunk, DocumentChunk):
            text = chunk.text
            chunk_id = chunk.chunk_id
            url = chunk.document_url or source_url
        else:
            text = str(chunk)
            chunk_id = str(uuid.uuid4())
            url = source_url

        words = text.split()
        if len(words) < self.config.min_chunk_tokens:
            return []

        # Trim context if exceeding max limit
        if len(words) > self.config.max_chunk_tokens:
            text = " ".join(words[: self.config.max_chunk_tokens])

        target_perspectives = perspectives or self.config.perspectives
        pairs: List[QAPair] = []

        for p in target_perspectives:
            try:
                # If provider is MockProvider, use deterministic synthesis
                if isinstance(self.provider, MockProvider):
                    q, a = self._mock_synthesis(text, p)
                else:
                    prompt = self._build_synthesis_prompt(text, p)
                    res = await self.provider.generate(
                        prompt=prompt,
                        system_prompt=self.config.system_prompt,
                        temperature=self.config.temperature,
                    )
                    parsed = self._parse_llm_response(res.response if hasattr(res, "response") else str(res))
                    if not parsed:
                        continue
                    q, a = parsed

                # Validate minimum answer length
                if len(a.split()) < self.config.min_answer_words:
                    continue

                # Factual alignment check
                is_aligned, score = self.validator.validate(
                    source_context=text,
                    qa_pair=QAPair(question=q, answer=a),
                    min_score=self.config.min_factual_score,
                )

                if is_aligned:
                    pair = QAPair(
                        chunk_id=chunk_id,
                        source_url=url,
                        perspective=p,
                        question=q,
                        answer=a,
                        chatml_text=self.format_chatml(q, a, self.config.system_prompt),
                        factual_score=score,
                        is_aligned=is_aligned,
                        metadata={"source_word_count": len(words)},
                    )
                    pairs.append(pair)
            except Exception:
                # Gracefully handle single-pair synthesis errors
                continue

        return pairs

    async def synthesize_from_chunks(
        self,
        chunks: List[DocumentChunk],
        perspectives: Optional[List[SynthesisPerspective]] = None,
    ) -> List[QAPair]:
        """Synthesize instruction-tuning Q&A pairs from a batch of document chunks."""
        all_pairs: List[QAPair] = []
        for chunk in chunks:
            pairs = await self.synthesize_from_chunk(chunk, perspectives=perspectives)
            all_pairs.extend(pairs)
        return all_pairs
