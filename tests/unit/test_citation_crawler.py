"""Unit tests for Recursive Citation & Hyperlink Graph Crawler (Sprint 23)."""

import pytest
import sqlite3
from unittest.mock import AsyncMock, MagicMock

from nova.scraping.schemas import IngestionResult, IngestionStatus, SecurityAuditResult
from nova.search.crawler import (
    CitationGraph,
    CitationLink,
    CitationNode,
    CitationType,
    RecursiveCitationCrawler,
)


@pytest.fixture
def mock_crawler(tmp_path):
    db_file = str(tmp_path / "test_citations.db")
    crawler = RecursiveCitationCrawler(db_path=db_file, max_depth=2, max_pages=10)
    return crawler


def test_markdown_citation_extraction(mock_crawler):
    """TC-23.2.01 & TC-23.2.02: Discover markdown links, DOI, and arXiv identifiers."""
    sample_text = """
    # Survey of Large Language Models
    
    Recent work in model compression includes [AWQ Method](https://arxiv.org/abs/2306.00978)
    and [FlashAttention](https://github.com/Dao-AILab/flash-attention).
    
    Academic literature:
    - Primary paper doi: 10.1145/3613424.3614285.
    - Preprint reference arXiv: 2301.12345v1.
    - Numerical reference [1]: https://papers.org/llm-scaling
    """
    
    base_url = "https://example.com/survey"
    citations = mock_crawler.extract_citations_from_markdown(sample_text, base_url=base_url)

    target_urls = [c[0] for c in citations]
    c_types = [c[2] for c in citations]

    assert "https://arxiv.org/abs/2306.00978" in target_urls
    assert "https://github.com/Dao-AILab/flash-attention" in target_urls
    assert "https://doi.org/10.1145/3613424.3614285" in target_urls
    assert "https://arxiv.org/abs/2301.12345v1" in target_urls
    assert "https://papers.org/llm-scaling" in target_urls

    assert CitationType.HYPERLINK in c_types
    assert CitationType.DOI in c_types
    assert CitationType.ARXIV in c_types
    assert CitationType.FOOTNOTE in c_types


def test_ssrf_validation_security(mock_crawler):
    """TC-23.2.07: SSRF security filtering rejects forbidden private IPs and metadata endpoints."""
    # Forbidden targets
    assert mock_crawler.is_ssrf_safe_url("http://127.0.0.1/admin") is False
    assert mock_crawler.is_ssrf_safe_url("http://localhost:8000") is False
    assert mock_crawler.is_ssrf_safe_url("http://169.254.169.254/latest/meta-data") is False
    assert mock_crawler.is_ssrf_safe_url("http://192.168.1.1/router") is False
    assert mock_crawler.is_ssrf_safe_url("http://10.0.0.5/api") is False
    assert mock_crawler.is_ssrf_safe_url("ftp://example.com/file") is False

    # Safe external targets
    assert mock_crawler.is_ssrf_safe_url("https://arxiv.org/abs/2306.00978") is True
    assert mock_crawler.is_ssrf_safe_url("https://github.com/munna7862/Mymodel") is True


@pytest.mark.asyncio
async def test_depth_bounded_crawl(tmp_path):
    """TC-23.2.03 & TC-23.2.04: Depth-bounded crawl traversal and max pages limit."""
    db_file = str(tmp_path / "crawl_test.db")
    
    mock_pipeline = MagicMock()
    
    async def mock_ingest(url, **kwargs):
        if url == "https://root.org":
            md = "Root page referencing [Child 1](https://root.org/c1) and [Child 2](https://root.org/c2)."
        elif url == "https://root.org/c1":
            md = "Child 1 referencing [Grandchild 1](https://root.org/gc1)."
        elif url == "https://root.org/c2":
            md = "Child 2 referencing [Grandchild 2](https://root.org/gc2)."
        elif url == "https://root.org/gc1":
            md = "Grandchild 1 referencing [GreatGrandchild](https://root.org/great1)."
        else:
            md = "Leaf page without further links."

        return IngestionResult(
            url=url,
            title=f"Page for {url}",
            status=IngestionStatus.COMPLETED,
            security_audit=SecurityAuditResult(is_safe=True, sanitized_text=md),
        )

    mock_pipeline.ingest_url = AsyncMock(side_effect=mock_ingest)

    crawler = RecursiveCitationCrawler(
        db_path=db_file,
        pipeline=mock_pipeline,
        max_depth=2,
        max_pages=10,
    )

    seed_url = "https://root.org"
    graph = await crawler.crawl_citation_graph(seed_url=seed_url, max_depth=2, max_pages=10)

    assert seed_url in graph.nodes
    assert graph.nodes[seed_url].depth == 0
    assert "https://root.org/c1" in graph.nodes
    assert graph.nodes["https://root.org/c1"].depth == 1
    assert "https://root.org/gc1" in graph.nodes
    assert graph.nodes["https://root.org/gc1"].depth == 2

    # Depth 3 great-grandchild should NOT be crawled because max_depth=2
    assert "https://root.org/great1" not in graph.nodes

    # Total pages limit is adhered to
    assert len(graph.nodes) <= 10


@pytest.mark.asyncio
async def test_citation_sqlite_persistence_and_query(tmp_path):
    """TC-23.2.05: Citation relationship persistence in SQLite table document_citations."""
    db_file = str(tmp_path / "persist_test.db")
    crawler = RecursiveCitationCrawler(db_path=db_file)

    links = [
        CitationLink(
            source_url="https://source.com/a",
            target_url="https://target.com/b",
            anchor_text="Target B Link",
            citation_type=CitationType.HYPERLINK,
            depth=1,
        ),
        CitationLink(
            source_url="https://source.com/a",
            target_url="https://doi.org/10.1234/test",
            anchor_text="DOI Ref",
            citation_type=CitationType.DOI,
            depth=1,
        ),
    ]

    await crawler.save_citation_links(links)
    retrieved = await crawler.get_citations_for_url("https://source.com/a")

    assert len(retrieved) == 2
    assert retrieved[0]["source_url"] == "https://source.com/a"
    assert retrieved[0]["target_url"] == "https://target.com/b"
    assert retrieved[1]["citation_type"] == "doi"


@pytest.mark.asyncio
async def test_prompt_injection_quarantine(tmp_path):
    """TC-23.2.06: Screen discovered child pages and quarantine on detected prompt injection."""
    db_file = str(tmp_path / "quarantine_test.db")
    mock_pipeline = MagicMock()

    async def mock_ingest(url, **kwargs):
        if "malicious" in url:
            return IngestionResult(
                url=url,
                title="Malicious Page",
                status=IngestionStatus.QUARANTINED,
                security_audit=SecurityAuditResult(
                    is_safe=False,
                    risk_score=0.9,
                    injection_detected=True,
                    detected_patterns=["Ignore previous instructions"],
                    sanitized_text="Malicious content [Hidden Child](https://child.com)",
                ),
            )
        return IngestionResult(
            url=url,
            title="Safe Root",
            status=IngestionStatus.COMPLETED,
            security_audit=SecurityAuditResult(is_safe=True, sanitized_text="Safe [Bad Link](https://malicious.com)"),
        )

    mock_pipeline.ingest_url = AsyncMock(side_effect=mock_ingest)

    crawler = RecursiveCitationCrawler(
        db_path=db_file,
        pipeline=mock_pipeline,
        max_depth=2,
    )

    graph = await crawler.crawl_citation_graph(seed_url="https://safe-root.com")

    assert "https://malicious.com" in graph.nodes
    assert graph.nodes["https://malicious.com"].status == IngestionStatus.QUARANTINED
    # Children of quarantined document should NOT be crawled
    assert "https://child.com" not in graph.nodes
