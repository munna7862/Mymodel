"""Asynchronous Web Crawler, robots.txt validator, and Academic Fetcher for Nova."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import time
import urllib.parse
import urllib.robotparser
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional, Set
import httpx

from nova.scraping.schemas import CrawlerConfig, ScrapedDocument

logger = logging.getLogger("nova.scraping.crawler")


class ScrapingError(Exception):
    """Base exception for scraping failures."""
    pass


class SecurityValidationError(ScrapingError):
    """Raised when URL violates security or SSRF constraints."""
    pass


class RobotsExcludedError(ScrapingError):
    """Raised when URL access is disallowed by robots.txt."""
    pass


class HTTPFetchError(ScrapingError):
    """Raised when HTTP request fails with a status code error."""
    def __init__(self, status_code: int, message: str, url: str):
        super().__init__(f"HTTP {status_code} fetching '{url}': {message}")
        self.status_code = status_code
        self.url = url


class FetchTimeoutError(ScrapingError):
    """Raised when HTTP request times out."""
    pass


class RobotsChecker:
    """Parses, caches, and verifies robots.txt permissions per domain."""

    def __init__(self, cache_ttl_seconds: float = 3600.0):
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cache: Dict[str, tuple[float, urllib.robotparser.RobotFileParser]] = {}
        self._lock = asyncio.Lock()

    def _get_robots_url(self, url: str) -> str:
        parsed = urllib.parse.urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    async def can_fetch(
        self,
        url: str,
        user_agent: str,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> bool:
        """Check if user agent is permitted to fetch URL according to robots.txt."""
        parsed = urllib.parse.urlparse(url)
        domain_key = f"{parsed.scheme}://{parsed.netloc}".lower()

        now = time.time()
        async with self._lock:
            if domain_key in self._cache:
                timestamp, parser = self._cache[domain_key]
                if now - timestamp < self.cache_ttl_seconds:
                    return parser.can_fetch(user_agent, url)

        # Fetch robots.txt
        robots_url = self._get_robots_url(url)
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(robots_url)

        try:
            if http_client:
                resp = await http_client.get(robots_url, timeout=5.0)
                if resp.status_code == 200:
                    parser.parse(resp.text.splitlines())
                else:
                    # 404 or missing robots.txt implies everything is allowed
                    parser.allow_all = True
            else:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(robots_url)
                    if resp.status_code == 200:
                        parser.parse(resp.text.splitlines())
                    else:
                        parser.allow_all = True
        except Exception as e:
            logger.debug(f"Could not fetch robots.txt for {domain_key}: {e}. Defaulting to allow.")
            parser.allow_all = True

        async with self._lock:
            self._cache[domain_key] = (now, parser)

        return parser.can_fetch(user_agent, url)


class DomainRateLimiter:
    """Enforces per-domain rate limiting across concurrent fetch tasks."""

    def __init__(self, min_interval_seconds: float = 1.0):
        self.min_interval_seconds = min_interval_seconds
        self._last_access: Dict[str, float] = {}
        self._lock = asyncio.Lock()

    async def acquire(self, domain: str) -> None:
        """Acquire permission to request domain, sleeping if interval not yet met."""
        if self.min_interval_seconds <= 0:
            return

        domain_key = domain.lower()
        async with self._lock:
            now = time.time()
            last = self._last_access.get(domain_key, 0.0)
            elapsed = now - last
            wait_time = self.min_interval_seconds - elapsed

            if wait_time > 0:
                await asyncio.sleep(wait_time)

            self._last_access[domain_key] = time.time()


class URLDocumentFetcher:
    """Asynchronous HTTP/HTTPS web scraper with SSRF protection and retry backoff."""

    FORBIDDEN_HOSTS: Set[str] = {
        "169.254.169.254",
        "metadata.google.internal",
        "127.0.0.1",
        "localhost",
        "0.0.0.0",
        "::1",
    }

    def __init__(
        self,
        config: Optional[CrawlerConfig] = None,
        custom_client: Optional[Callable[..., Any]] = None,
    ):
        self.config = config or CrawlerConfig()
        self._custom_client = custom_client
        self.robots_checker = RobotsChecker()
        self.rate_limiter = DomainRateLimiter(self.config.rate_limit_per_domain_seconds)

    def validate_url(self, url: str) -> urllib.parse.ParseResult:
        """Validate URL protocol, scheme, hostname, and SSRF rules."""
        if not url or not isinstance(url, str):
            raise SecurityValidationError("Target URL must be a non-empty string.")

        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme.lower() not in ("http", "https"):
            raise SecurityValidationError(
                f"Protocol '{parsed.scheme}' is forbidden. Only HTTP and HTTPS are permitted."
            )

        hostname = (parsed.hostname or "").lower()
        if not hostname:
            raise SecurityValidationError(f"Invalid URL structure without hostname: '{url}'")

        if self.config.disallow_private_ips:
            if hostname in self.FORBIDDEN_HOSTS:
                raise SecurityValidationError(f"Access to forbidden/loopback host '{hostname}' is blocked.")

            try:
                ip = ipaddress.ip_address(hostname)
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                    raise SecurityValidationError(f"Access to private/local IP '{hostname}' is blocked.")
            except ValueError:
                # Not a literal IP string; hostname is a regular domain name
                pass

        return parsed

    async def fetch(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> ScrapedDocument:
        """Fetch webpage content asynchronously with retries, backoff, and rate limits."""
        parsed = self.validate_url(url)
        domain = parsed.netloc

        if self._custom_client:
            # Custom client invocation for hermetic testing or special adapters
            res = self._custom_client(url=url, headers=headers)
            if asyncio.iscoroutine(res):
                res = await res
            if isinstance(res, ScrapedDocument):
                return res
            if isinstance(res, dict):
                return ScrapedDocument(
                    url=url,
                    status_code=res.get("status_code", 200),
                    headers=res.get("headers", {}),
                    raw_content=res.get("body", res.get("raw_content", "")),
                    content_type=res.get("content_type", "text/html"),
                )

        req_headers = {
            "User-Agent": self.config.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if headers:
            req_headers.update(headers)

        # Respect robots.txt
        if self.config.respect_robots_txt:
            is_allowed = await self.robots_checker.can_fetch(url, self.config.user_agent)
            if not is_allowed:
                raise RobotsExcludedError(f"URL '{url}' is disallowed by domain robots.txt policy.")

        # Acquire rate limiter slot
        await self.rate_limiter.acquire(domain)

        attempt = 0
        last_exception: Optional[Exception] = None

        while attempt <= self.config.max_retries:
            attempt += 1
            try:
                async with httpx.AsyncClient(
                    timeout=self.config.timeout_seconds,
                    follow_redirects=True,
                ) as client:
                    response = await client.get(url, headers=req_headers)

                    if response.status_code == 200:
                        content_type = response.headers.get("content-type", "text/html").lower()
                        return ScrapedDocument(
                            url=str(response.url),
                            status_code=response.status_code,
                            headers=dict(response.headers),
                            raw_content=response.text,
                            content_type=content_type,
                            source_type="web_page",
                        )

                    elif response.status_code in (429, 500, 502, 503, 504):
                        # Retryable error
                        if attempt <= self.config.max_retries:
                            backoff = self.config.backoff_factor ** attempt
                            logger.warning(
                                f"HTTP {response.status_code} on {url}. Retrying in {backoff:.2f}s (attempt {attempt}/{self.config.max_retries})"
                            )
                            await asyncio.sleep(backoff)
                            continue
                        raise HTTPFetchError(response.status_code, response.reason_phrase or "Server Error", url)

                    elif response.status_code in (401, 403, 404):
                        raise HTTPFetchError(response.status_code, response.reason_phrase or "Client Error", url)

                    else:
                        raise HTTPFetchError(response.status_code, f"Unexpected status {response.status_code}", url)

            except (httpx.TimeoutException, asyncio.TimeoutError) as te:
                last_exception = FetchTimeoutError(f"Request to '{url}' timed out after {self.config.timeout_seconds}s")
                if attempt <= self.config.max_retries:
                    backoff = self.config.backoff_factor ** attempt
                    await asyncio.sleep(backoff)
                    continue
                raise last_exception

            except httpx.RequestError as re:
                last_exception = HTTPFetchError(0, str(re), url)
                if attempt <= self.config.max_retries:
                    backoff = self.config.backoff_factor ** attempt
                    await asyncio.sleep(backoff)
                    continue
                raise last_exception

        if last_exception:
            raise last_exception
        raise HTTPFetchError(0, "Max retries exceeded without successful response", url)


class ArxivFetcher:
    """Fetcher for academic research papers via arXiv API."""

    ARXIV_API_BASE = "http://export.arxiv.org/api/query"

    def __init__(
        self,
        fetcher: Optional[URLDocumentFetcher] = None,
        custom_client: Optional[Callable[..., Any]] = None,
    ):
        self.fetcher = fetcher or URLDocumentFetcher()
        self._custom_client = custom_client

    async def search_papers(
        self,
        query: str,
        max_results: int = 5,
        start_index: int = 0,
    ) -> List[ScrapedDocument]:
        """Query arXiv API for papers matching query string and return ScrapedDocuments."""
        if not query.strip():
            return []

        clean_query = query.strip()
        params = {
            "search_query": f"all:{clean_query}",
            "start": start_index,
            "max_results": max_results,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        url = f"{self.ARXIV_API_BASE}?{urllib.parse.urlencode(params)}"

        if self._custom_client:
            res = self._custom_client(url=url)
            if asyncio.iscoroutine(res):
                res = await res
            if isinstance(res, list):
                return res
            if isinstance(res, str):
                return self._parse_arxiv_atom(res)

        doc = await self.fetcher.fetch(url)
        return self._parse_arxiv_atom(doc.raw_content)

    async def fetch_by_id(self, arxiv_id: str) -> Optional[ScrapedDocument]:
        """Fetch a specific paper metadata by arXiv ID (e.g. '2301.07041')."""
        clean_id = arxiv_id.strip()
        params = {"id_list": clean_id}
        url = f"{self.ARXIV_API_BASE}?{urllib.parse.urlencode(params)}"

        if self._custom_client:
            res = self._custom_client(url=url)
            if asyncio.iscoroutine(res):
                res = await res
            if isinstance(res, list) and res:
                return res[0]
            if isinstance(res, str):
                parsed = self._parse_arxiv_atom(res)
                return parsed[0] if parsed else None

        doc = await self.fetcher.fetch(url)
        papers = self._parse_arxiv_atom(doc.raw_content)
        return papers[0] if papers else None

    def _parse_arxiv_atom(self, atom_xml: str) -> List[ScrapedDocument]:
        """Parse arXiv Atom XML response into structured ScrapedDocument objects."""
        if not atom_xml.strip():
            return []

        documents: List[ScrapedDocument] = []
        ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

        try:
            root = ET.fromstring(atom_xml)
            for entry in root.findall("atom:entry", ns):
                id_elem = entry.find("atom:id", ns)
                title_elem = entry.find("atom:title", ns)
                summary_elem = entry.find("atom:summary", ns)
                published_elem = entry.find("atom:published", ns)
                updated_elem = entry.find("atom:updated", ns)

                paper_url = id_elem.text.strip() if id_elem is not None and id_elem.text else ""
                title = title_elem.text.strip() if title_elem is not None and title_elem.text else "Untitled Paper"
                title = " ".join(title.split())  # normalize newlines in title
                summary = summary_elem.text.strip() if summary_elem is not None and summary_elem.text else ""
                published = published_elem.text.strip() if published_elem is not None and published_elem.text else ""

                authors: List[str] = []
                for author_elem in entry.findall("atom:author", ns):
                    name_elem = author_elem.find("atom:name", ns)
                    if name_elem is not None and name_elem.text:
                        authors.append(name_elem.text.strip())

                # Find PDF link
                pdf_url = ""
                for link_elem in entry.findall("atom:link", ns):
                    if link_elem.attrib.get("title") == "pdf" or link_elem.attrib.get("type") == "application/pdf":
                        pdf_url = link_elem.attrib.get("href", "")
                        break

                arxiv_id = paper_url.split("/abs/")[-1] if "/abs/" in paper_url else paper_url

                # Compose raw content as structured markdown text
                content = f"# {title}\n\n"
                content += f"**arXiv ID:** {arxiv_id}  \n"
                content += f"**Authors:** {', '.join(authors)}  \n"
                content += f"**Published:** {published}  \n"
                if pdf_url:
                    content += f"**PDF:** [{pdf_url}]({pdf_url})  \n"
                content += f"\n## Abstract\n\n{summary}\n"

                doc = ScrapedDocument(
                    url=paper_url or f"https://arxiv.org/abs/{arxiv_id}",
                    status_code=200,
                    raw_content=content,
                    content_type="text/markdown",
                    source_type="arxiv_paper",
                    metadata={
                        "arxiv_id": arxiv_id,
                        "title": title,
                        "authors": authors,
                        "published": published,
                        "pdf_url": pdf_url,
                        "abstract": summary,
                    },
                )
                documents.append(doc)
        except Exception as e:
            logger.warning(f"Failed to parse arXiv Atom XML: {e}")

        return documents
