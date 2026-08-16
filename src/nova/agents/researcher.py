"""Researcher Role: Identifies relevant evidence, decomposes inquiries, and structures findings."""

from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Protocol, Sequence
from uuid import uuid4

from nova.agents.schemas import (
    CognitiveHandoff,
    EvidenceItem,
    ResearchOutput,
    RoleConfig,
    RoleType,
)
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest

logger = logging.getLogger("nova.agents.researcher")


class EvidenceProvider(Protocol):
    """Abstract protocol for evidence retrieval (Phase 6 decoupled from Phase 12 web search)."""

    async def query_evidence(self, query: str, limit: int = 5) -> List[EvidenceItem]:
        """Retrieve relevant evidence items matching the given query."""
        ...


class InMemoryEvidenceProvider:
    """Default hermetic in-memory evidence provider."""

    def __init__(self, seed_items: Optional[Sequence[EvidenceItem]] = None) -> None:
        self._items: List[EvidenceItem] = list(seed_items) if seed_items else []

    def add_evidence(self, item: EvidenceItem) -> None:
        """Add an evidence item to the repository."""
        self._items.append(item)

    async def query_evidence(self, query: str, limit: int = 5) -> List[EvidenceItem]:
        """Query evidence by keyword match or return top items."""
        if not self._items:
            return []

        query_tokens = set(re.findall(r"\w+", query.lower()))
        scored: List[tuple[float, EvidenceItem]] = []

        for item in self._items:
            item_tokens = set(re.findall(r"\w+", item.content.lower()))
            overlap = len(query_tokens & item_tokens)
            score = (overlap / max(len(query_tokens), 1)) * item.confidence
            if overlap > 0 or not query_tokens:
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        if scored:
            return [item for _, item in scored[:limit]]
        
        # Fallback if no direct overlap but items exist and query is broad
        return self._items[:limit]


class WebSearchEvidenceProvider:
    """Autonomous search engine evidence provider for ResearcherRole."""

    def __init__(self, search_manager: Optional[Any] = None):
        if search_manager is None:
            from nova.search.providers import SearchEngineManager
            self.search_manager = SearchEngineManager()
        else:
            self.search_manager = search_manager

    async def query_evidence(self, query: str, limit: int = 5) -> List[EvidenceItem]:
        """Query web search provider and convert results to EvidenceItems."""
        try:
            results = await self.search_manager.search(query=query, max_results=limit)
            items: List[EvidenceItem] = []
            for r in results:
                items.append(
                    EvidenceItem(
                        content=f"{r.title}: {r.snippet}" if r.snippet else r.title,
                        source=r.url,
                        confidence=r.score,
                        relevance_score=r.score,
                        metadata={"rank": r.rank, "engine": r.source_engine, "published_date": r.published_date},
                    )
                )
            return items
        except Exception as e:
            logger.warning("Web search evidence retrieval failed: %s", e)
            return []


class ResearcherRole:
    """Researcher cognitive role conditioned for evidentiary inquiry and question decomposition."""

    SYSTEM_PROMPT = """You are the RESEARCHER in a multi-agent cognitive architecture.
Your sole mandate is to investigate the given claim objectively:
1. Decompose the claim into specific sub-questions.
2. Formulate factual queries and identify supporting or conflicting evidence.
3. List open, unresolved questions.
4. Provide an objective confidence estimate (0.0 to 1.0) and a concise summary.

Respond STRICTLY with valid JSON matching this schema:
{
  "sub_questions": ["q1", "q2"],
  "unresolved_questions": ["uq1"],
  "confidence": 0.75,
  "summary": "Concise factual research summary"
}
"""

    def __init__(
        self,
        model_provider: ModelProvider,
        evidence_provider: Optional[EvidenceProvider] = None,
        config: Optional[RoleConfig] = None,
    ) -> None:
        self.model_provider = model_provider
        self.evidence_provider = evidence_provider or InMemoryEvidenceProvider()
        self.config = config or RoleConfig()

    async def execute(self, handoff: CognitiveHandoff) -> CognitiveHandoff:
        """Execute researcher role on input handoff and return updated compact handoff."""
        logger.info("Executing Researcher role for claim: %s", handoff.claim)

        # 1. Fetch available evidence from abstract provider
        evidence_items = await self.evidence_provider.query_evidence(handoff.claim, limit=5)
        evidence_snippets = "\n".join([f"- [{e.source}] {e.content} (conf: {e.confidence})" for e in evidence_items]) or "None available."

        # 2. Build prompt for model
        user_prompt = f"""Focal Claim: {handoff.claim}
Available Retrieved Evidence:
{evidence_snippets}

Analyze this claim, decompose sub-questions, and return valid JSON."""

        system_prompt = self.config.system_prompt_override or self.SYSTEM_PROMPT
        request = GenerationRequest(
            prompt=f"{system_prompt}\n\n{user_prompt}",
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
            timeout=self.config.timeout_seconds,
        )

        tokens_consumed = 0
        try:
            result = await self.model_provider.generate(request)
            tokens_consumed = result.usage.total_tokens
            parsed = self._parse_json_response(result.text, handoff.claim, evidence_items)
        except Exception as err:
            logger.warning("Researcher model generation failed, falling back to heuristic parsing: %s", err)
            parsed = self._fallback_research(handoff.claim, evidence_items)

        research_output = ResearchOutput(
            claim=handoff.claim,
            sub_questions=parsed.get("sub_questions", [f"What are the factual foundations of '{handoff.claim}'?"]),
            evidence_items=evidence_items,
            unresolved_questions=parsed.get("unresolved_questions", []),
            confidence=float(parsed.get("confidence", 0.5)),
            summary=parsed.get("summary", f"Research conducted for claim '{handoff.claim}' with {len(evidence_items)} evidence references."),
            raw_token_count=tokens_consumed,
        )

        # 3. Update compact handoff
        handoff.research = research_output
        handoff.evidence_refs = [f"{e.source}: {e.content[:80]}" for e in evidence_items] if evidence_items else []
        handoff.confidence = research_output.confidence
        handoff.compact_summary = research_output.summary
        handoff.current_stage = RoleType.CRITIC
        handoff.stage_history.append(RoleType.RESEARCHER.value)

        return handoff

    def _parse_json_response(
        self, text: str, claim: str, evidence_items: List[EvidenceItem]
    ) -> Dict[str, Any]:
        """Extract and validate JSON from model completion."""
        try:
            clean_text = text.strip()
            if "```json" in clean_text:
                clean_text = clean_text.split("```json", 1)[1].split("```", 1)[0].strip()
            elif "```" in clean_text:
                clean_text = clean_text.split("```", 1)[1].split("```", 1)[0].strip()

            data = json.loads(clean_text)
            if isinstance(data, dict) and ("sub_questions" in data or "summary" in data):
                return data
        except Exception:
            pass

        return self._fallback_research(claim, evidence_items)

    def _fallback_research(self, claim: str, evidence_items: List[EvidenceItem]) -> Dict[str, Any]:
        """Deterministic heuristic fallback when LLM is offline or malformed."""
        has_evidence = len(evidence_items) > 0
        base_confidence = sum(e.confidence for e in evidence_items) / len(evidence_items) if has_evidence else 0.35
        
        return {
            "sub_questions": [
                f"What direct empirical proof supports '{claim}'?",
                f"Are there known boundary conditions or exceptions for '{claim}'?",
            ],
            "unresolved_questions": [] if has_evidence else [f"Is there independent corroboration for '{claim}'?"],
            "confidence": min(max(base_confidence, 0.1), 0.95),
            "summary": f"Identified {len(evidence_items)} evidence references addressing '{claim}'.",
        }
