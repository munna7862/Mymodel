"""Integration tests for Autonomous Web Search, Crawling & Synthesis Pipeline (Sprint 23)."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock

from nova.agents.researcher import ResearcherRole, WebSearchEvidenceProvider
from nova.agents.schemas import CognitiveHandoff
from nova.model.mock import MockProvider
from nova.scraping.schemas import IngestionResult, IngestionStatus, SecurityAuditResult
from nova.search.crawler import RecursiveCitationCrawler
from nova.search.providers import MockSearchProvider, SearchEngineManager, SearchResult
from nova.search.synthesizer import MultiDocumentResearchSynthesizer


@pytest.mark.asyncio
async def test_end_to_end_search_crawl_synthesis_flow(tmp_path):
    """TC-23.4.01 & TC-23.4.02: End-to-end multi-engine search, citation crawl, and dossier generation."""
    db_file = str(tmp_path / "integration_search.db")
    dossier_dir = tmp_path / "dossiers"

    # 1. Setup mock search provider with seeded results
    seeded_results = [
        SearchResult(
            rank=1,
            title="Activation-aware Weight Quantization",
            url="https://knowledge.org/awq",
            snippet="AWQ protects salient weights with 4-bit compression.",
            source_engine="mock",
        ),
        SearchResult(
            rank=2,
            title="Quantization Benchmark Study",
            url="https://knowledge.org/benchmark",
            snippet="Evaluation across edge GPUs shows 3x speedup.",
            source_engine="mock",
        ),
    ]
    search_manager = SearchEngineManager(
        providers=[MockSearchProvider(seeded_results={"quantization": seeded_results})]
    )

    # 2. Execute search
    results = await search_manager.search(query="quantization for edge llms", max_results=2)
    assert len(results) == 2

    # 3. Setup crawler with simulated page fetching
    mock_pipeline = MagicMock()

    async def mock_ingest(url, **kwargs):
        if url == "https://knowledge.org/awq":
            text = "AWQ overview. See citation [1]: https://knowledge.org/benchmark and link [Repo](https://knowledge.org/repo)."
        else:
            text = "Benchmark analysis for edge quantization."

        return IngestionResult(
            url=url,
            title=f"Doc: {url}",
            status=IngestionStatus.COMPLETED,
            security_audit=SecurityAuditResult(is_safe=True, sanitized_text=text),
        )

    mock_pipeline.ingest_url = AsyncMock(side_effect=mock_ingest)

    crawler = RecursiveCitationCrawler(db_path=db_file, pipeline=mock_pipeline, max_depth=1, max_pages=5)
    
    crawled_docs = []
    for res in results:
        graph = await crawler.crawl_citation_graph(seed_url=res.url, max_depth=1)
        for u, node in graph.nodes.items():
            crawled_docs.append({
                "url": node.url,
                "title": node.title,
                "text": node.cleaned_content or res.snippet,
                "content_hash": node.content_hash,
            })

    assert len(crawled_docs) >= 2

    # 4. Synthesize research dossier
    synthesizer = MultiDocumentResearchSynthesizer(output_dir=str(dossier_dir))
    dossier = synthesizer.synthesize(query="quantization for edge llms", documents=crawled_docs)
    saved_file = synthesizer.save_dossier(dossier)

    assert saved_file.exists()
    assert dossier.query == "quantization for edge llms"
    assert len(dossier.sources) >= 2


@pytest.mark.asyncio
async def test_researcher_role_with_web_search_evidence_provider():
    """TC-23.4.04: Integration between ResearcherRole and WebSearchEvidenceProvider."""
    seeded = [
        SearchResult(
            rank=1,
            title="Dolphin 3.0 Alignment Report",
            url="https://models.org/dolphin3",
            snippet="Dolphin 3.0 is aligned with Direct Preference Optimization for instruction following.",
            source_engine="mock",
            score=0.95,
        )
    ]
    mock_search = MockSearchProvider(seeded_results={"dolphin": seeded})
    evidence_provider = WebSearchEvidenceProvider(search_manager=SearchEngineManager(providers=[mock_search]))

    model = MockProvider(model_name="mock-dolphin-3b")
    researcher = ResearcherRole(model_provider=model, evidence_provider=evidence_provider)

    handoff = CognitiveHandoff(claim="Dolphin 3.0 model alignment using DPO")
    updated_handoff = await researcher.execute(handoff)

    assert updated_handoff.research is not None
    assert len(updated_handoff.research.evidence_items) >= 1
    assert "https://models.org/dolphin3" in updated_handoff.research.evidence_items[0].source
