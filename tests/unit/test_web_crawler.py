"""Unit tests for URLDocumentFetcher, RobotsChecker, and ArxivFetcher (Suite 21.1)."""

import pytest
import pytest_asyncio
import time
from unittest.mock import AsyncMock, patch

from nova.scraping.crawler import (
    ArxivFetcher,
    CrawlerConfig,
    DomainRateLimiter,
    FetchTimeoutError,
    HTTPFetchError,
    RobotsChecker,
    RobotsExcludedError,
    SecurityValidationError,
    URLDocumentFetcher,
)
from nova.scraping.schemas import ScrapedDocument


@pytest.mark.asyncio
async def test_tc_21_1_01_fetch_valid_webpage_custom_client():
    """TC-21.1.01: Fetch valid HTML webpage with custom client."""
    html_content = "<html><head><title>Test Page</title></head><body><h1>Hello World</h1></body></html>"

    def mock_client(url: str, headers=None):
        return {
            "status_code": 200,
            "body": html_content,
            "headers": {"content-type": "text/html; charset=utf-8"},
        }

    fetcher = URLDocumentFetcher(custom_client=mock_client)
    doc = await fetcher.fetch("https://example.org/test")

    assert doc.url == "https://example.org/test"
    assert doc.status_code == 200
    assert doc.raw_content == html_content
    assert doc.content_type == "text/html"
    assert len(doc.content_hash) == 64  # SHA-256 length


@pytest.mark.asyncio
async def test_tc_21_1_02_arxiv_fetcher_parse_atom():
    """TC-21.1.02: Fetch arXiv paper abstract and metadata via arXiv Atom API."""
    mock_atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>http://arxiv.org/abs/2301.07041v1</id>
        <title>Attention Is All You Need In Cognition</title>
        <summary>This paper investigates transformer self-attention in cognitive agent loops.</summary>
        <published>2023-01-17T18:00:00Z</published>
        <author><name>Alice Smith</name></author>
        <author><name>Bob Jones</name></author>
        <link href="http://arxiv.org/pdf/2301.07041v1.pdf" title="pdf" type="application/pdf"/>
      </entry>
    </feed>
    """

    arxiv = ArxivFetcher(custom_client=lambda url: mock_atom_xml)
    papers = await arxiv.search_papers("transformer cognition", max_results=1)

    assert len(papers) == 1
    paper = papers[0]
    assert paper.metadata["arxiv_id"] == "2301.07041v1"
    assert paper.metadata["title"] == "Attention Is All You Need In Cognition"
    assert paper.metadata["authors"] == ["Alice Smith", "Bob Jones"]
    assert "pdf" in paper.metadata["pdf_url"]
    assert "# Attention Is All You Need In Cognition" in paper.raw_content
    assert "Alice Smith, Bob Jones" in paper.raw_content


@pytest.mark.asyncio
async def test_tc_21_1_03_domain_rate_limiting():
    """TC-21.1.03: Domain rate-limiting enforces minimum inter-request delay."""
    limiter = DomainRateLimiter(min_interval_seconds=0.1)

    t0 = time.time()
    await limiter.acquire("api.example.com")
    await limiter.acquire("api.example.com")
    elapsed = time.time() - t0

    assert elapsed >= 0.08  # Tolerates small timer drift


@pytest.mark.asyncio
async def test_tc_21_1_04_robots_checker_disallow():
    """TC-21.1.04: Parse robots.txt and respect Disallow / Allow rules."""
    checker = RobotsChecker()
    mock_robots_txt = "User-agent: *\nDisallow: /private/\nAllow: /public/\n"

    mock_client = AsyncMock()
    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.text = mock_robots_txt
    mock_client.get.return_value = mock_resp

    can_fetch_public = await checker.can_fetch(
        "https://site.org/public/page", "NovaBot/2.0", http_client=mock_client
    )
    can_fetch_private = await checker.can_fetch(
        "https://site.org/private/secret", "NovaBot/2.0", http_client=mock_client
    )

    assert can_fetch_public is True
    assert can_fetch_private is False


@pytest.mark.asyncio
async def test_tc_21_1_05_http_fetch_errors():
    """TC-21.1.05: Handle HTTP 404 (Not Found) and HTTP 403 (Forbidden)."""
    fetcher = URLDocumentFetcher(CrawlerConfig(respect_robots_txt=False, max_retries=0))

    with patch("httpx.AsyncClient.get") as mock_get:
        mock_resp = AsyncMock()
        mock_resp.status_code = 404
        mock_resp.reason_phrase = "Not Found"
        mock_get.return_value = mock_resp

        with pytest.raises(HTTPFetchError) as exc_info:
            await fetcher.fetch("https://example.org/nonexistent")

        assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_tc_21_1_06_http_retry_backoff_on_503():
    """TC-21.1.06: Handle HTTP 503 with exponential backoff."""
    fetcher = URLDocumentFetcher(
        CrawlerConfig(respect_robots_txt=False, max_retries=2, backoff_factor=1.05, rate_limit_per_domain_seconds=0.0)
    )

    resp_503 = AsyncMock()
    resp_503.status_code = 503
    resp_503.reason_phrase = "Service Unavailable"

    resp_200 = AsyncMock()
    resp_200.status_code = 200
    resp_200.url = "https://example.org/flaky"
    resp_200.headers = {"content-type": "text/html"}
    resp_200.text = "<html>Success</html>"

    with patch("httpx.AsyncClient.get", side_effect=[resp_503, resp_200]):
        doc = await fetcher.fetch("https://example.org/flaky")
        assert doc.status_code == 200
        assert doc.raw_content == "<html>Success</html>"


@pytest.mark.asyncio
async def test_tc_21_1_07_timeout_handling():
    """TC-21.1.07: Network timeout exceeding configured threshold."""
    import httpx
    config = CrawlerConfig(timeout_seconds=0.01, max_retries=0, respect_robots_txt=False, rate_limit_per_domain_seconds=0.0)
    fetcher = URLDocumentFetcher(config=config)

    with patch("httpx.AsyncClient.get", side_effect=httpx.TimeoutException("Connection timed out")):
        with pytest.raises(FetchTimeoutError):
            await fetcher.fetch("https://slow-server.org/page")



def test_tc_21_1_08_ssrf_validation_rejections():
    """TC-21.1.08: Reject SSRF attempts (loopback, private IP, non-http schemes)."""
    fetcher = URLDocumentFetcher(CrawlerConfig(disallow_private_ips=True))

    # Loopback IP
    with pytest.raises(SecurityValidationError):
        fetcher.validate_url("http://127.0.0.1/admin")

    # Localhost
    with pytest.raises(SecurityValidationError):
        fetcher.validate_url("http://localhost:8000/metrics")

    # Private Class C IP
    with pytest.raises(SecurityValidationError):
        fetcher.validate_url("http://192.168.1.1/router")

    # Metadata service
    with pytest.raises(SecurityValidationError):
        fetcher.validate_url("http://169.254.169.254/latest/meta-data/")

    # Non-HTTP protocol
    with pytest.raises(SecurityValidationError):
        fetcher.validate_url("file:///etc/passwd")

    with pytest.raises(SecurityValidationError):
        fetcher.validate_url("ftp://ftp.example.com/dump")
