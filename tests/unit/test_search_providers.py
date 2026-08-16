"""Unit tests for Multi-Engine Search Providers (Sprint 23)."""

import pytest
import httpx
from unittest.mock import AsyncMock, MagicMock

from nova.search.providers import (
    DuckDuckGoSearchProvider,
    MockSearchProvider,
    RateLimitExceededError,
    SafeSearchLevel,
    SearchEngineManager,
    SearchProviderError,
    SearchQuery,
    SearchResult,
    SearXNGSearchProvider,
)


@pytest.mark.asyncio
async def test_mock_search_provider_deterministic():
    """TC-23.1.08: Hermetic offline mock search provider returning deterministic results."""
    provider = MockSearchProvider()
    query = SearchQuery(query="machine learning quantization", max_results=3)
    results = await provider.search(query)

    assert len(results) == 3
    assert results[0].rank == 1
    assert "Quantization" in results[0].title
    assert "https://mock-knowledge.org/articles/" in results[0].url
    assert results[0].source_engine == "mock"
    assert results[0].score >= results[1].score


@pytest.mark.asyncio
async def test_mock_search_provider_seeded():
    """TC-23.1.08: Hermetic mock provider with custom seeded results."""
    seeded = [
        SearchResult(
            rank=1,
            title="Custom Seeded Article",
            url="https://example.org/seeded-1",
            snippet="Seeded snippet text for testing.",
            source_engine="mock",
            score=1.0,
        )
    ]
    provider = MockSearchProvider(seeded_results={"special_topic": seeded})
    query = SearchQuery(query="This is a special_topic search", max_results=5)
    results = await provider.search(query)

    assert len(results) == 1
    assert results[0].title == "Custom Seeded Article"
    assert results[0].url == "https://example.org/seeded-1"


@pytest.mark.asyncio
async def test_duckduckgo_search_html_parsing():
    """TC-23.1.01: DuckDuckGo Lite search provider execution with mock HTML response."""
    mock_html = """
    <html>
    <body>
    <div class="result results_links results_links_deep web-result">
        <div class="result__body">
            <h2 class="result__title">
                <a class="result__a" href="/uddg?uddg=https%3A%2F%2Farxiv.org%2Fabs%2F2306.00978">AWQ: Activation-aware Weight Quantization</a>
            </h2>
            <a class="result__snippet" href="/uddg?uddg=https%3A%2F%2Farxiv.org%2Fabs%2F2306.00978">
                AWQ is an efficient, accurate, hardware-friendly 4-bit weight-only quantization method for LLMs.
            </a>
        </div>
    </div>
    <div class="result results_links results_links_deep web-result">
        <div class="result__body">
            <h2 class="result__title">
                <a class="result__a" href="https://github.com/mit-han-lab/llm-awq">GitHub - mit-han-lab/llm-awq</a>
            </h2>
            <a class="result__snippet" href="https://github.com/mit-han-lab/llm-awq">
                Official code release for AWQ quantization library.
            </a>
        </div>
    </div>
    </body>
    </html>
    """

    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_response = MagicMock(spec=httpx.Response)
    mock_response.status_code = 200
    mock_response.text = mock_html
    mock_client.post.return_value = mock_response

    provider = DuckDuckGoSearchProvider(http_client=mock_client)
    query = SearchQuery(query="AWQ quantization", max_results=5)
    results = await provider.search(query)

    assert len(results) == 2
    assert results[0].rank == 1
    assert results[0].title == "AWQ: Activation-aware Weight Quantization"
    assert results[0].url == "https://arxiv.org/abs/2306.00978"
    assert "4-bit weight-only" in results[0].snippet

    assert results[1].rank == 2
    assert results[1].url == "https://github.com/mit-han-lab/llm-awq"


@pytest.mark.asyncio
async def test_searxng_search_json_parsing():
    """TC-23.1.02: SearXNG provider execution with mock JSON response."""
    mock_json = {
        "results": [
            {
                "url": "https://arxiv.org/abs/2301.12345",
                "title": "Deep Learning Acceleration",
                "content": "A comprehensive survey on LLM optimization.",
                "publishedDate": "2023-01-15",
                "engine": "google",
                "score": 0.95,
                "engines": ["google", "bing"],
            }
        ]
    }

    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_response = MagicMock(spec=httpx.Response)
    mock_response.status_code = 200
    mock_response.json.return_value = mock_json
    mock_client.get.return_value = mock_response

    provider = SearXNGSearchProvider(base_url="http://searxng.test", http_client=mock_client)
    query = SearchQuery(query="deep learning acceleration", max_results=5)
    results = await provider.search(query)

    assert len(results) == 1
    assert results[0].title == "Deep Learning Acceleration"
    assert results[0].url == "https://arxiv.org/abs/2301.12345"
    assert results[0].source_engine == "searxng:google"
    assert results[0].published_date == "2023-01-15"


@pytest.mark.asyncio
async def test_search_query_domain_filtering():
    """TC-23.1.03: Query filtering (domain inclusion and exclusion)."""
    seeded = [
        SearchResult(rank=1, title="Arxiv Paper", url="https://arxiv.org/abs/123", source_engine="mock"),
        SearchResult(rank=2, title="Spam Blog", url="https://spamblog.com/post", source_engine="mock"),
        SearchResult(rank=3, title="GitHub Repo", url="https://github.com/repo", source_engine="mock"),
    ]
    provider = MockSearchProvider(seeded_results={"test": seeded})

    # Test exclusion
    q_exclude = SearchQuery(query="test", domain_exclude=["spamblog.com"])
    res_exclude = await provider.search(q_exclude)
    assert len(res_exclude) == 2
    assert all("spamblog.com" not in r.url for r in res_exclude)

    # Test allowlist filter
    q_filter = SearchQuery(query="test", domain_filter=["arxiv.org"])
    res_filter = await provider.search(q_filter)
    assert len(res_filter) == 1
    assert res_filter[0].url == "https://arxiv.org/abs/123"


@pytest.mark.asyncio
async def test_search_engine_manager_fallback():
    """TC-23.1.04 & TC-23.1.05: Fallback cascade when primary provider fails."""
    failing_client = AsyncMock(spec=httpx.AsyncClient)
    mock_response = MagicMock(spec=httpx.Response)
    mock_response.status_code = 429
    failing_client.post.return_value = mock_response

    failing_provider = DuckDuckGoSearchProvider(http_client=failing_client)
    fallback_mock = MockSearchProvider()

    manager = SearchEngineManager(
        providers=[failing_provider],
        default_fallback=fallback_mock,
    )

    results = await manager.search(query="resilient search query", max_results=3)
    assert len(results) == 3
    assert results[0].source_engine == "mock"


@pytest.mark.asyncio
async def test_search_query_validation_error():
    """TC-23.1.06: Reject empty or invalid query string."""
    provider = MockSearchProvider()
    with pytest.raises(ValueError):
        await provider.search(SearchQuery(query="   "))
