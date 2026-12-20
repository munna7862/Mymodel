"""Multi-Engine Search Provider Abstraction for Nova.

Provides an extensible, resilient search engine provider interface with support
for DuckDuckGo (HTML/Lite), SearXNG, offline/mock providers, multi-provider fallback,
safe search, domain exclusions, and rate-limiting.
"""

from __future__ import annotations

import abc
import asyncio
import html
import logging
import re
import time
import urllib.parse
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Set
import httpx
from pydantic import BaseModel, Field

logger = logging.getLogger("nova.search.providers")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SearchEngineType(str, Enum):
    DUCKDUCKGO = "duckduckgo"
    SEARXNG = "searxng"
    MOCK = "mock"
    CUSTOM = "custom"


class SafeSearchLevel(str, Enum):
    STRICT = "strict"
    MODERATE = "moderate"
    OFF = "off"


class SearchQuery(BaseModel):
    """Normalized query parameters for search operations."""
    query: str = Field(..., min_length=1, max_length=500, description="Search query string")
    max_results: int = Field(default=5, ge=1, le=50, description="Maximum results to return")
    safe_search: SafeSearchLevel = Field(default=SafeSearchLevel.MODERATE, description="Safe search level")
    domain_filter: Optional[List[str]] = Field(default=None, description="Allowlist of domains")
    domain_exclude: Optional[List[str]] = Field(default=None, description="Blocklist of domains")
    time_range: Optional[str] = Field(default=None, description="Time filter (e.g. 'd', 'w', 'm', 'y')")
    region: Optional[str] = Field(default=None, description="Region/country code (e.g. 'us-en', 'wt-wt')")


class SearchResult(BaseModel):
    """Type-safe normalized search result."""
    rank: int = Field(..., ge=1, description="Result rank position (1-indexed)")
    title: str = Field(..., description="Title of the search result")
    url: str = Field(..., description="Normalized URL")
    snippet: str = Field(default="", description="Text snippet or abstract")
    source_engine: str = Field(default="search_engine", description="Name of the provider engine")
    published_date: Optional[str] = Field(default=None, description="Published date string if available")
    score: float = Field(default=1.0, ge=0.0, le=1.0, description="Relevance confidence score")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Engine-specific metadata")


class SearchProviderError(Exception):
    """Base exception for search provider errors."""
    pass


class RateLimitExceededError(SearchProviderError):
    """Raised when search provider hits HTTP 429 or rate limits."""
    pass


class SearchEngineProvider(abc.ABC):
    """Abstract Base Class for search engine providers."""

    engine_type: SearchEngineType = SearchEngineType.CUSTOM

    @abc.abstractmethod
    async def search(self, query: SearchQuery) -> List[SearchResult]:
        """Execute search query asynchronously and return list of SearchResults."""
        pass

    @abc.abstractmethod
    def health_check(self) -> bool:
        """Verify provider availability and operational readiness."""
        pass

    def _filter_results(self, results: List[SearchResult], query: SearchQuery) -> List[SearchResult]:
        """Apply domain allowlist and blocklist filters to raw results."""
        filtered = []
        for r in results:
            try:
                parsed = urllib.parse.urlparse(r.url)
                hostname = (parsed.hostname or "").lower()
            except Exception:
                continue

            # Check domain exclude
            if query.domain_exclude:
                if any(hostname == exc.lower() or hostname.endswith(f".{exc.lower()}") for exc in query.domain_exclude):
                    continue

            # Check domain filter (allowlist)
            if query.domain_filter:
                if not any(hostname == inc.lower() or hostname.endswith(f".{inc.lower()}") for inc in query.domain_filter):
                    continue

            filtered.append(r)

        # Re-index ranks
        for idx, item in enumerate(filtered, start=1):
            item.rank = idx

        return filtered[:query.max_results]


class DuckDuckGoSearchProvider(SearchEngineProvider):
    """DuckDuckGo HTML/Lite search provider requiring zero paid API keys."""

    engine_type = SearchEngineType.DUCKDUCKGO
    HTML_SEARCH_URL = "https://html.duckduckgo.com/html/"
    LITE_SEARCH_URL = "https://lite.duckduckgo.com/lite/"

    def __init__(
        self,
        timeout_seconds: float = 10.0,
        user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        rate_limit_delay_seconds: float = 1.0,
        http_client: Optional[httpx.AsyncClient] = None,
    ):
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent
        self.rate_limit_delay_seconds = rate_limit_delay_seconds
        self._custom_client = http_client
        self._last_request_time: float = 0.0
        self._lock = asyncio.Lock()

    def health_check(self) -> bool:
        return True

    def _extract_duckduckgo_url(self, raw_url: str) -> str:
        """Extract target URL from DuckDuckGo redirect wrapper /uddg?uddg=..."""
        if "/uddg?uddg=" in raw_url or "uddg=" in raw_url:
            parsed = urllib.parse.urlparse(raw_url)
            qs = urllib.parse.parse_qs(parsed.query)
            if "uddg" in qs:
                return qs["uddg"][0]
        return raw_url

    def _clean_html_text(self, raw_html: str) -> str:
        """Strip HTML tags and unescape entities."""
        cleaned = re.sub(r"<[^>]+>", " ", raw_html)
        cleaned = html.unescape(cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()

    def _parse_html_results(self, response_text: str) -> List[SearchResult]:
        """Parse HTML responses from DuckDuckGo HTML endpoint."""
        results: List[SearchResult] = []
        
        # Match result blocks in DuckDuckGo HTML layout
        result_pattern = re.compile(
            r'<a\s+class="result__snippet[^>]*href="([^"]+)"[^>]*>(.*?)</a>|'
            r'<a\s+class="result__url[^>]*href="([^"]+)"[^>]*>(.*?)</a>|'
            r'<div class="result__body">.*?<h2[^>]*>\s*<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?<a class="result__snippet"[^>]*>(.*?)</a>',
            re.DOTALL | re.IGNORECASE,
        )

        # Simpler robust regex matching results block
        blocks = re.findall(r'<div class="result results_links[^"]*">(.*?)</div>\s*</div>', response_text, re.DOTALL)
        if not blocks:
            # Fallback block matching
            blocks = re.findall(r'<div class="result__body">(.*?)</div>', response_text, re.DOTALL)

        rank = 1
        for block in blocks:
            link_match = re.search(r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.DOTALL)
            snippet_match = re.search(r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>', block, re.DOTALL)

            if link_match:
                raw_href = link_match.group(1).strip()
                title_raw = link_match.group(2).strip()
                clean_url = self._extract_duckduckgo_url(html.unescape(raw_href))
                clean_title = self._clean_html_text(title_raw)
                clean_snippet = self._clean_html_text(snippet_match.group(1)) if snippet_match else ""

                if clean_url.startswith("http://") or clean_url.startswith("https://"):
                    results.append(
                        SearchResult(
                            rank=rank,
                            title=clean_title or clean_url,
                            url=clean_url,
                            snippet=clean_snippet,
                            source_engine=self.engine_type.value,
                            score=max(0.1, round(1.0 - (rank - 1) * 0.05, 2)),
                        )
                    )
                    rank += 1

        return results

    async def search(self, query: SearchQuery) -> List[SearchResult]:
        if not query.query.strip():
            raise ValueError("Search query cannot be empty.")

        async with self._lock:
            elapsed = time.time() - self._last_request_time
            if elapsed < self.rate_limit_delay_seconds:
                await asyncio.sleep(self.rate_limit_delay_seconds - elapsed)
            self._last_request_time = time.time()

        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }

        form_data = {
            "q": query.query,
            "b": "",
            "kl": query.region or "wt-wt",
        }

        # Safe search parameter
        if query.safe_search == SafeSearchLevel.STRICT:
            form_data["p"] = "1"
        elif query.safe_search == SafeSearchLevel.OFF:
            form_data["p"] = "-1"
        else:
            form_data["p"] = "-2"

        try:
            if self._custom_client:
                resp = await self._custom_client.post(
                    self.HTML_SEARCH_URL,
                    data=form_data,
                    headers=headers,
                    timeout=self.timeout_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=self.timeout_seconds, follow_redirects=True) as client:
                    resp = await client.post(
                        self.HTML_SEARCH_URL,
                        data=form_data,
                        headers=headers,
                    )

            if resp.status_code == 429:
                raise RateLimitExceededError("DuckDuckGo rate limit encountered (HTTP 429).")
            if resp.status_code != 200:
                raise SearchProviderError(f"DuckDuckGo returned HTTP {resp.status_code}")

            raw_results = self._parse_html_results(resp.text)
            return self._filter_results(raw_results, query)
        except (RateLimitExceededError, ValueError):
            raise
        except Exception as e:
            logger.warning("DuckDuckGo search failed (%s)", type(e).__name__)
            raise SearchProviderError(f"DuckDuckGo search failed: {e}") from e


class SearXNGSearchProvider(SearchEngineProvider):
    """SearXNG meta-search provider querying a self-hosted or public SearXNG JSON API."""

    engine_type = SearchEngineType.SEARXNG

    def __init__(
        self,
        base_url: str = "http://localhost:8080",
        timeout_seconds: float = 10.0,
        http_client: Optional[httpx.AsyncClient] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._custom_client = http_client

    def health_check(self) -> bool:
        return True

    async def search(self, query: SearchQuery) -> List[SearchResult]:
        if not query.query.strip():
            raise ValueError("Search query cannot be empty.")

        params: Dict[str, Any] = {
            "q": query.query,
            "format": "json",
        }
        if query.safe_search == SafeSearchLevel.STRICT:
            params["safesearch"] = "2"
        elif query.safe_search == SafeSearchLevel.OFF:
            params["safesearch"] = "0"
        else:
            params["safesearch"] = "1"

        if query.time_range:
            params["time_range"] = query.time_range

        search_url = f"{self.base_url}/search"

        try:
            if self._custom_client:
                resp = await self._custom_client.get(search_url, params=params, timeout=self.timeout_seconds)
            else:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.get(search_url, params=params)

            if resp.status_code == 429:
                raise RateLimitExceededError("SearXNG rate limit encountered (HTTP 429).")
            if resp.status_code != 200:
                raise SearchProviderError(f"SearXNG returned HTTP {resp.status_code}")

            data = resp.json()
            raw_items = data.get("results", [])
            results: List[SearchResult] = []

            for idx, item in enumerate(raw_items, start=1):
                url = item.get("url", "").strip()
                title = item.get("title", "").strip()
                snippet = item.get("content", "").strip()
                published_date = item.get("publishedDate")
                engine = item.get("engine", self.engine_type.value)

                if url:
                    results.append(
                        SearchResult(
                            rank=idx,
                            title=title or url,
                            url=url,
                            snippet=snippet,
                            source_engine=f"searxng:{engine}",
                            published_date=str(published_date) if published_date else None,
                            score=min(1.0, max(0.0, float(item.get("score") or 1 / idx))),
                            metadata={"engines": item.get("engines", [])},
                        )
                    )

            return self._filter_results(results, query)
        except (RateLimitExceededError, ValueError):
            raise
        except Exception as e:
            logger.warning("SearXNG search failed (%s)", type(e).__name__)
            raise SearchProviderError(f"SearXNG search failed: {e}") from e


class MockSearchProvider(SearchEngineProvider):
    """Hermetic mock search provider for unit tests, offline operation, and offline fallback."""

    engine_type = SearchEngineType.MOCK

    def __init__(self, seeded_results: Optional[Dict[str, List[SearchResult]]] = None):
        self._seeded: Dict[str, List[SearchResult]] = seeded_results or {}

    def health_check(self) -> bool:
        return True

    def seed_results(self, query_keyword: str, results: List[SearchResult]) -> None:
        self._seeded[query_keyword.lower()] = results

    async def search(self, query: SearchQuery) -> List[SearchResult]:
        if not query.query.strip():
            raise ValueError("Search query cannot be empty.")

        q_lower = query.query.lower().strip()
        matched: List[SearchResult] = []

        # Check seeded exact or partial matches
        for key, res_list in self._seeded.items():
            if key in q_lower or q_lower in key:
                matched.extend(res_list)
                break

        if not matched:
            # Deterministic default mock generation
            slug = urllib.parse.quote_plus(query.query[:40])
            for i in range(1, query.max_results + 1):
                matched.append(
                    SearchResult(
                        rank=i,
                        title=f"Knowledge Article: {query.query.title()} (Part {i})",
                        url=f"https://mock-knowledge.org/articles/{slug}-p{i}",
                        snippet=f"Detailed informational synthesis for '{query.query}'. Key finding {i}: Verified factual source analysis.",
                        source_engine=self.engine_type.value,
                        published_date="2026-08-16",
                        score=round(1.0 - (i - 1) * 0.1, 2),
                    )
                )

        return self._filter_results(matched, query)


class SearchEngineManager:
    """Manages search providers, dynamic fallback cascades, and query routing."""

    def __init__(
        self,
        providers: Optional[List[SearchEngineProvider]] = None,
        default_fallback: Optional[SearchEngineProvider] = None,
    ):
        self.providers: List[SearchEngineProvider] = providers or [
            DuckDuckGoSearchProvider(),
        ]
        self.fallback_provider = default_fallback

    def add_provider(self, provider: SearchEngineProvider, priority: int = -1) -> None:
        """Register a search provider."""
        if priority >= 0 and priority < len(self.providers):
            self.providers.insert(priority, provider)
        else:
            self.providers.append(provider)

    async def search(
        self,
        query: str | SearchQuery,
        max_results: int = 5,
        safe_search: SafeSearchLevel = SafeSearchLevel.MODERATE,
        domain_filter: Optional[List[str]] = None,
        domain_exclude: Optional[List[str]] = None,
    ) -> List[SearchResult]:
        """Execute query across providers with automatic cascade fallback."""
        if isinstance(query, str):
            if not query.strip():
                raise ValueError("Search query cannot be empty.")
            search_q = SearchQuery(
                query=query.strip(),
                max_results=max_results,
                safe_search=safe_search,
                domain_filter=domain_filter,
                domain_exclude=domain_exclude,
            )
        else:
            search_q = query

        last_error: Optional[Exception] = None

        # Try primary and registered providers sequentially
        for provider in self.providers:
            try:
                results = await provider.search(search_q)
                if results:
                    return results
            except Exception as e:
                logger.info(f"Provider {provider.engine_type.value} failed: {e}. Trying next provider.")
                last_error = e

        # Simulations require an explicitly injected provider.
        if self.fallback_provider is None:
            if last_error is not None:
                raise SearchProviderError("No search provider was available.") from last_error
            return []

        logger.warning(f"All primary providers failed or returned empty. Using fallback provider {self.fallback_provider.engine_type.value}.")
        try:
            return await self.fallback_provider.search(search_q)
        except Exception as e:
            if last_error:
                raise SearchProviderError(f"All search providers and fallback failed: {e}") from last_error
            raise SearchProviderError(f"Fallback search provider failed: {e}") from e
