"""One mission's bounded, read-only web research and inspectable progress."""

from __future__ import annotations

import asyncio
import os
import re
import time
from datetime import datetime, timezone
from typing import Literal, get_args

import httpx
from pydantic import BaseModel, Field

from nova.learning.research import ResearchReport
from nova.scraping.cleanser import ContentCleanser
from nova.scraping.crawler import DomainRateLimiter
from nova.scraping.sanitizer import WebSecuritySanitizer
from nova.scraping.schemas import ScrapedDocument
from nova.search.providers import (
    DuckDuckGoSearchProvider, SearchProviderError, SearchQuery, SearchResult, SearXNGSearchProvider,
)
from nova.search.web_access import PageRejected, bounded_client, fetch_public, public_url
from nova.tools.local_research import _STOP_WORDS, _WORD, _best_excerpt

Engine = Literal["duckduckgo", "searxng", "crossref"]
ENGINES = get_args(Engine)
MAX_QUERIES = 3
MAX_PAGES = 6
NETWORK_SECONDS = 45.0


class QueryVisit(BaseModel):
    query: str
    counterevidence: bool = False
    status: Literal["searching", "empty", "failed", "found", "timed out", "cancelled"] = "searching"


class PageVisit(BaseModel):
    url: str
    status: Literal["fetching", "accepted", "rejected", "duplicate", "failed", "timed out", "cancelled"] = "fetching"
    source_id: int | None = None
    final_url: str | None = None


class VerificationCheck(BaseModel):
    status: str
    coverage: float = Field(ge=0, le=1)


class WebTrace(BaseModel):
    engine: Engine
    queries: list[QueryVisit] = Field(default_factory=list)
    pages: list[PageVisit] = Field(default_factory=list)
    checks: list[VerificationCheck] = Field(default_factory=list)
    note: str = ""

    def record(self, report: ResearchReport) -> None:
        self.checks.append(VerificationCheck(status=report.status, coverage=report.coverage))


def focused_queries(goal: str) -> list[str]:
    """Keep model output, working notes and external text out of outgoing queries."""
    normalized = " ".join(goal.split())
    parts = re.split(r"\s*(?:[;?]|\b(?:and how|and why|versus|vs\.?|and)\b)\s*", normalized, flags=re.I)
    queries = [p.strip()[:450] for p in parts if len(p.strip()) >= 3]
    if len(queries) < 2:
        return [normalized[:450]]
    return list(dict.fromkeys(queries))[:2]


def _passage(doc: ScrapedDocument, goal: str) -> dict[str, str]:
    """Ingest into the mission only. Do not publish raw pages to the shared index."""
    if doc.status_code != 200 or doc.source_type != "web_page":
        raise PageRejected("Unexpected document")
    cleaned = ContentCleanser().clean_document(doc)
    audit = WebSecuritySanitizer().sanitize(cleaned.markdown_content)
    if (not audit.is_safe or audit.injection_detected or not cleaned.content_hash
            or re.search(r"<\||\|>|\[/?INST\]", audit.sanitized_text, re.I)):
        raise PageRejected("Unsafe document")
    terms = {w for w in _WORD.findall(goal.casefold()) if len(w) >= 2} - _STOP_WORDS
    text = audit.sanitized_text
    score, excerpt, start = _best_excerpt(text, terms)
    if not score:
        raise PageRejected("No relevant passage")
    hit = {
        "url": str(public_url(doc.url)), "excerpt": excerpt, "content_hash": cleaned.content_hash,
        "chunk_id": f"web-{cleaned.content_hash[:16]}-{start}", "source_type": doc.source_type,
        "risk_score": str(audit.risk_score), "fetched_at": doc.fetched_at.isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if start:
        hit["clipped_start"] = "yes"
    if start + len(excerpt) < len(text):
        hit["clipped_end"] = "yes"
    return hit


async def _crossref(client: httpx.AsyncClient, query: str) -> list[SearchResult]:
    """Discover primary publisher links. Catalogue fields never become evidence."""
    response = await client.get(
        "https://api.crossref.org/works",
        params={"query.bibliographic": query, "rows": 6, "select": "resource"},
        headers={"User-Agent": "NovaResearch/1.0"},
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("message"), dict):
        raise SearchProviderError("Unexpected Crossref response")
    items = payload["message"].get("items")
    if not isinstance(items, list):
        raise SearchProviderError("Unexpected Crossref items")
    results = []
    for item in items[:6]:
        try:
            url = item["resource"]["primary"]["URL"]
        except (KeyError, TypeError):
            continue
        if isinstance(url, str) and url.startswith("https://"):
            results.append(SearchResult(rank=len(results) + 1, url=url, title=url, source_engine="crossref"))
    return results


class ScheduledLimits(BaseModel, frozen=True, extra="forbid"):
    """Per-attempt caps for authorized worker searches."""
    queries: int = Field(ge=1, le=2, strict=True)
    pages: int = Field(ge=2, le=4, strict=True)


class LiveResearch:
    """Provider configuration. Only the operator may configure the SearXNG endpoint."""

    def __init__(self, engine: Engine = "duckduckgo", *, scheduled: ScheduledLimits | None = None):
        if engine not in ENGINES:
            raise ValueError("Unsupported live search engine.")
        self.engine = engine
        self.scheduled = scheduled
        self.limiter = DomainRateLimiter()
        self.search_limiter = DomainRateLimiter()

    async def search(self, query: str) -> list[SearchResult]:
        await self.search_limiter.acquire(self.engine)
        async with bounded_client() as client:
            if self.engine == "crossref":
                return await _crossref(client, query)
            if self.engine == "searxng":
                endpoint = os.getenv("NOVA_SEARXNG_URL", "http://localhost:8080")
                provider = SearXNGSearchProvider(endpoint, http_client=client)
            else:
                provider = DuckDuckGoSearchProvider(http_client=client)
            return await provider.search(SearchQuery(query=query, max_results=6))

    async def fetch(self, url: str) -> ScrapedDocument:
        return await fetch_public(url, self.limiter)


class ResearchSession:
    def __init__(self, client: LiveResearch, goal: str, trace: WebTrace):
        self.client = client
        self.goal = goal
        self.trace = trace
        self.seen: set[str] = set()
        self.remaining = NETWORK_SECONDS
        self.rounds = 0
        self.max_queries = client.scheduled.queries if client.scheduled else MAX_QUERIES
        self.max_pages = client.scheduled.pages if client.scheduled else MAX_PAGES

    async def expand(self, passages: list[dict[str, str]], disputed: bool = False) -> bool:
        """Initial subqueries followed by at most one independent check."""
        if self.rounds >= 2 or self.remaining <= 0:
            return False
        # A scheduled goal is one explicit permission. Do not split it into other searches.
        queries = [self.goal] if self.client.scheduled else focused_queries(self.goal)
        if self.rounds:
            suffix = " conflicting evidence" if disputed else " independent sources"
            queries = [" ".join(self.goal.split())[:450] + suffix]
        self.rounds += 1
        before = len(passages)
        self.seen.update(hit["url"] for hit in passages)
        started = time.monotonic()
        try:
            async with asyncio.timeout(self.remaining):
                for query in queries:
                    if len(self.trace.queries) >= self.max_queries or len(self.trace.pages) >= self.max_pages:
                        break
                    await self._collect(query, passages)
                    self.trace.queries[-1].counterevidence = self.rounds == 2 and disputed and before > 0
                    if self.trace.queries[-1].status == "failed":
                        self.trace.note = "Search provider unavailable. No substitute results were used."
                        self.remaining = 0
                        break
        except (TimeoutError, asyncio.CancelledError) as exc:
            stopped = isinstance(exc, asyncio.CancelledError)
            status = "cancelled" if stopped else "timed out"
            self.trace.note = "Web research cancelled." if stopped else "Web time limit reached."
            for query_visit in self.trace.queries:
                if query_visit.status == "searching":
                    query_visit.status = status
            for page_visit in self.trace.pages:
                if page_visit.status == "fetching":
                    page_visit.status = status
            self.remaining = 0
            if stopped:
                raise
        finally:
            self.remaining -= time.monotonic() - started
        return len(passages) > before

    async def _collect(self, query: str, passages: list[dict[str, str]]) -> None:
        visit = QueryVisit(query=query)
        self.trace.queries.append(visit)
        try:
            results = await self.client.search(query)
        except (SearchProviderError, httpx.HTTPError, ValueError, OSError):
            visit.status = "failed"
            return
        visit.status = "empty"
        count = 0
        for result in results[:6]:
            if count >= 2 or len(self.trace.pages) >= self.max_pages:
                break
            engine = result.source_engine.casefold().split(":")
            if engine[0] != self.client.engine or "mock" in engine:
                continue
            try:
                url = str(public_url(result.url))
            except (PageRejected, httpx.InvalidURL):
                continue
            if url in self.seen:
                continue
            visit.status = "found"
            self.seen.add(url)
            count += 1
            page = PageVisit(url=url)
            self.trace.pages.append(page)
            try:
                doc = await self.client.fetch(url)
                hit = await asyncio.to_thread(_passage, doc, self.goal)
                page.final_url = hit["url"]
                if any(hit["url"] == p["url"] or hit["content_hash"] == p.get("content_hash") for p in passages):
                    page.status = "duplicate"
                    continue
                self.seen.add(hit["url"])
                passages.append(hit)
                page.status = "accepted"
                page.source_id = len(passages)
            except (ValueError, httpx.InvalidURL, RecursionError, UnicodeError, LookupError):
                page.status = "rejected"
            except (OSError, httpx.HTTPError):
                page.status = "failed"
