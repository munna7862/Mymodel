"""Network boundaries exercised without an external dependency."""

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest

from nova.scraping.crawler import DomainRateLimiter
from nova.search import web_access
from nova.search.live import LiveResearch, focused_queries
from nova.search.web_access import MAX_BYTES, PageRejected, fetch_public, public_url, resolve_public


class Chunks(httpx.AsyncByteStream):
    def __init__(self, *parts):
        self.parts = parts

    async def __aiter__(self):
        for part in self.parts:
            yield part


def reply(status=200, body=b"", **headers):
    return httpx.Response(status, headers=headers, stream=Chunks(body))


@pytest.mark.parametrize("url", [
    "http://example.org", "file:///tmp/private", "https://localhost", "https://127.0.0.1",
    "https://[::1]", "https://news.example.org:8080", "https://user:pass@example.org",
    "https://mock-knowledge.org/articles/fake", "https://www.mock-knowledge.org/articles/fake",
])
def test_result_url_policy(url):
    with pytest.raises(PageRejected):
        public_url(url)


@pytest.mark.asyncio
@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.2", "169.254.169.254", "::1", "ff02::1"])
async def test_mixed_dns_fails_closed(monkeypatch, address):
    records = [(0, 0, 0, "", ("8.8.8.8", 443)), (0, 0, 0, "", (address, 443))]
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", AsyncMock(return_value=records))
    with pytest.raises(PageRejected):
        await resolve_public("publisher.org")


@pytest.mark.asyncio
async def test_public_redirect_rechecks_host_tls_and_robots(monkeypatch):
    dns = AsyncMock(side_effect=["8.8.8.8", "8.8.4.4"])
    monkeypatch.setattr(web_access, "resolve_public", dns)
    requests = []

    async def respond(self, request):
        requests.append(request)
        if request.url.path == "/robots.txt":
            return reply(404)
        if request.url.path == "/first":
            return reply(302, location="https://other.org/second")
        return reply(200, b"<p>A public page</p>", **{"content-type": "text/html"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    doc = await fetch_public("https://example.org/first?query=1", DomainRateLimiter(0))
    assert doc.url == "https://other.org/second"
    assert [r.url.path for r in requests] == ["/robots.txt", "/first", "/robots.txt", "/second"]
    assert not requests[0].url.query
    assert [r.url.host for r in requests] == ["8.8.8.8"] * 2 + ["8.8.4.4"] * 2
    assert [r.headers["host"] for r in requests] == ["example.org"] * 2 + ["other.org"] * 2
    assert all(r.extensions["sni_hostname"] == r.headers["host"] for r in requests)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["robots", "redirect", "loop", "oversize", "gzip", "binary", "unavailable"])
async def test_unusable_pages_rejected(monkeypatch, case):
    monkeypatch.setattr(web_access, "resolve_public", AsyncMock(return_value="8.8.8.8"))
    paths = []

    async def respond(self, request):
        paths.append(request.url.path)
        if request.url.path == "/robots.txt":
            if case == "robots":
                return reply(200, b"User-agent: *\nDisallow: /")
            return reply(503 if case == "unavailable" else 404)
        if case == "redirect":
            return reply(302, location="https://127.0.0.1/test")
        if case == "loop":
            return reply(302, location="/redirected")
        if case == "oversize":
            return httpx.Response(200, headers={"content-type": "text/html"},
                                  stream=Chunks(b"a" * MAX_BYTES, b"x"))
        if case == "gzip":
            return reply(200, **{"content-type": "text/html", "content-encoding": "gzip"})
        return reply(200, **{"content-type": "image/png"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    with pytest.raises(PageRejected):
        await fetch_public("https://example.org/first", DomainRateLimiter(0))
    if case in ("robots", "unavailable"):
        assert paths == ["/robots.txt"]
    assert len(paths) <= 2 * (1 + web_access.MAX_REDIRECTS)


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", ["duckduckgo", "searxng"])
async def test_both_adapters_return_real_result_shape(monkeypatch, engine):
    async def respond(self, request):
        if engine == "duckduckgo":
            assert request.url.host == "html.duckduckgo.com"
            return reply(200, b'<div class="result__body"><a class="result__a" '
                              b'href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fpage">Title</a></div>')
        assert request.url.host == "operator.example.org"
        return reply(200, b'{"results":[{"url":"https://example.org/page","title":"Title","score":4.3}]}')

    monkeypatch.setenv("NOVA_SEARXNG_URL", "https://operator.example.org")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    hit, = await LiveResearch(engine).search("a public query")
    assert hit.url == "https://example.org/page" and hit.source_engine.startswith(engine)


def test_decomposition_is_focused_and_bounded():
    assert focused_queries("Saturn rings and Jupiter moons") == ["Saturn rings", "Jupiter moons"]
    assert len(focused_queries("first; second; third")) == 2
    assert len(focused_queries("x" * 4096)[0]) <= 450


@pytest.mark.parametrize("rules,expected", [
    ("Disallow: /private/*", False),
    ("Disallow: /*.pdf$", False),
    ("Allow: /\nDisallow: /private/", False),
    ("Disallow: /private/$", True),
    ("Disallow: /other/\nUser-agent: NovaResearch\nDisallow: /private", False),
    ("Disallow: /other/\nUser-agent: DifferentBot\nDisallow: /private", True),
])
def test_robots_patterns_and_rule_order(rules, expected):
    url = public_url("https://example.org/private/file.pdf")
    assert web_access.robots_allowed("User-agent: *\n" + rules, url) is expected


@pytest.mark.asyncio
async def test_crossref_uses_primary_publisher_urls_without_citing_metadata(monkeypatch):
    async def respond(self, request):
        assert request.url.host == "api.crossref.org"
        assert request.url.params["query.bibliographic"] == "Saturn rings"
        return reply(200, b'{"message":{"items":[{"title":["No publisher URL"]},'
                          b'{"title":["Catalogue title"],"resource":{"primary":{"URL":"https://example.org/page"}}}]}}')

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    hit, = await LiveResearch("crossref").search("Saturn rings")
    assert hit.url == "https://example.org/page" and hit.source_engine == "crossref"
    assert not hit.snippet
