"""Recursive Citation & Hyperlink Graph Crawler for Nova.

Enables depth-bounded recursive traversal of outgoing hyperlinks and academic citations
(Markdown links, DOI references, arXiv identifiers), constructing a document context graph
with SSRF protection, prompt injection screening, and SQLite relationship persistence.
"""

from __future__ import annotations

import asyncio
import collections
import ipaddress
import logging
import re
import socket
import sqlite3
import urllib.parse
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
import aiosqlite
from pydantic import BaseModel, Field

from nova.scraping.cleanser import ContentCleanser
from nova.scraping.crawler import ScrapingError, URLDocumentFetcher
from nova.scraping.pipeline import WebIngestionPipeline
from nova.scraping.sanitizer import WebSecuritySanitizer
from nova.scraping.schemas import (
    CleanedContent,
    CrawlerConfig,
    IngestionResult,
    IngestionStatus,
    ScrapedDocument,
)

logger = logging.getLogger("nova.search.crawler")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CitationType(str, Enum):
    HYPERLINK = "hyperlink"
    ACADEMIC_REF = "academic_ref"
    DOI = "doi"
    ARXIV = "arxiv"
    FOOTNOTE = "footnote"


class CitationNode(BaseModel):
    """A document node in the recursive citation graph."""
    url: str
    title: str = ""
    depth: int = 0
    content_hash: str = ""
    citation_type: CitationType = CitationType.HYPERLINK
    parent_urls: List[str] = Field(default_factory=list)
    status: IngestionStatus = IngestionStatus.COMPLETED
    risk_score: float = 0.0
    text_density_score: float = 1.0
    cleaned_content: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class CitationLink(BaseModel):
    """Directed citation edge connecting a parent document to a child target."""
    source_url: str
    target_url: str
    anchor_text: str = ""
    citation_type: CitationType = CitationType.HYPERLINK
    depth: int = 1
    discovered_at: datetime = Field(default_factory=_utc_now)


class CitationGraph(BaseModel):
    """Complete multi-depth document citation and context graph."""
    root_url: str
    nodes: Dict[str, CitationNode] = Field(default_factory=dict)
    links: List[CitationLink] = Field(default_factory=list)
    max_depth: int = 2
    total_pages: int = 0
    created_at: datetime = Field(default_factory=_utc_now)


class RecursiveCitationCrawler:
    """Discovers and traverses hyperlinks and academic citations across documents."""

    # Standard SSRF forbidden targets
    FORBIDDEN_HOSTNAMES: Set[str] = {
        "169.254.169.254",
        "metadata.google.internal",
        "127.0.0.1",
        "localhost",
        "0.0.0.0",
        "::1",
    }

    # Regex patterns for citations in text
    MARKDOWN_LINK_PATTERN = re.compile(r'\[([^\]]+)\]\((https?://[^\s\)]+|/[^\s\)]+)\)', re.IGNORECASE)
    DOI_PATTERN = re.compile(r'(?:https?://(?:dx\.)?doi\.org/|doi:\s*)(10\.\d{4,9}/[-._;()/:A-Z0-9]+)', re.IGNORECASE)
    ARXIV_PATTERN = re.compile(r'(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:\s*)(\d{4}\.\d{4,5}(?:v\d+)?)', re.IGNORECASE)
    NUMERIC_CITATION_PATTERN = re.compile(r'\[(\d+)\]:\s*(https?://[^\s]+)', re.IGNORECASE)

    def __init__(
        self,
        db_path: str = "data/memory/nova_memory.db",
        pipeline: Optional[WebIngestionPipeline] = None,
        sanitizer: Optional[WebSecuritySanitizer] = None,
        cleanser: Optional[ContentCleanser] = None,
        max_depth: int = 2,
        max_pages: int = 10,
        same_domain_only: bool = False,
    ):
        self.db_path = db_path
        self.pipeline = pipeline or WebIngestionPipeline(db_path=db_path)
        self.sanitizer = sanitizer or WebSecuritySanitizer()
        self.cleanser = cleanser or ContentCleanser()
        self.max_depth = max_depth
        self.max_pages = max_pages
        self.same_domain_only = same_domain_only
        self.init_sync_schema()

    def init_sync_schema(self) -> None:
        """Ensure SQLite table for document citations exists."""
        if self.db_path != ":memory:" and not self.db_path.startswith("file:"):
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        conn = sqlite3.connect(self.db_path)
        try:
            with conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS document_citations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        source_url TEXT NOT NULL,
                        target_url TEXT NOT NULL,
                        anchor_text TEXT,
                        citation_type TEXT NOT NULL,
                        depth INTEGER NOT NULL,
                        discovered_at TEXT NOT NULL,
                        UNIQUE(source_url, target_url, citation_type)
                    );
                """)
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_citations_source ON document_citations(source_url);
                """)
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_citations_target ON document_citations(target_url);
                """)
        finally:
            conn.close()

    def is_ssrf_safe_url(self, url: str) -> bool:
        """Validate that URL does not target localhost, private subnets, or metadata services."""
        try:
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme.lower() not in ("http", "https"):
                return False

            hostname = (parsed.hostname or "").lower().strip()
            if not hostname:
                return False

            if hostname in self.FORBIDDEN_HOSTNAMES:
                return False

            # Check IP address resolution
            try:
                ip_obj = ipaddress.ip_address(hostname)
                if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
                    return False
            except ValueError:
                # Not a literal IP, valid domain hostname
                pass

            return True
        except Exception:
            return False

    def normalize_target_url(self, raw_url: str, base_url: str) -> Optional[str]:
        """Resolve and clean target URL against parent base URL."""
        raw_url = raw_url.strip()
        if not raw_url:
            return None

        # Resolve relative URLs
        resolved = urllib.parse.urljoin(base_url, raw_url)
        # Strip fragment identifiers
        parsed = urllib.parse.urlparse(resolved)
        clean = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, parsed.query, ""))

        if self.is_ssrf_safe_url(clean):
            return clean
        return None

    def extract_citations_from_markdown(self, markdown_text: str, base_url: str) -> List[Tuple[str, str, CitationType]]:
        """Extract outgoing links, academic DOI refs, and arXiv IDs from markdown text."""
        extracted: List[Tuple[str, str, CitationType]] = []
        seen_targets: Set[str] = set()

        # 1. Standard markdown links [anchor](url)
        for match in self.MARKDOWN_LINK_PATTERN.finditer(markdown_text):
            anchor = match.group(1).strip()
            raw_url = match.group(2).strip()
            target_url = self.normalize_target_url(raw_url, base_url)
            if target_url and target_url not in seen_targets and target_url != base_url:
                seen_targets.add(target_url)
                extracted.append((target_url, anchor, CitationType.HYPERLINK))

        # 2. Footnote / Numeric reference links [1]: http://...
        for match in self.NUMERIC_CITATION_PATTERN.finditer(markdown_text):
            num = match.group(1).strip()
            raw_url = match.group(2).strip()
            target_url = self.normalize_target_url(raw_url, base_url)
            if target_url and target_url not in seen_targets and target_url != base_url:
                seen_targets.add(target_url)
                extracted.append((target_url, f"[{num}] Reference", CitationType.FOOTNOTE))

        # 3. DOI references
        for match in self.DOI_PATTERN.finditer(markdown_text):
            doi_val = match.group(1).strip().rstrip(".,;:)]}")
            doi_url = f"https://doi.org/{doi_val}"
            if self.is_ssrf_safe_url(doi_url) and doi_url not in seen_targets and doi_url != base_url:
                seen_targets.add(doi_url)
                extracted.append((doi_url, f"DOI:{doi_val}", CitationType.DOI))

        # 4. arXiv references
        for match in self.ARXIV_PATTERN.finditer(markdown_text):
            arxiv_val = match.group(1).strip().rstrip(".,;:)]}")
            arxiv_url = f"https://arxiv.org/abs/{arxiv_val}"
            if self.is_ssrf_safe_url(arxiv_url) and arxiv_url not in seen_targets and arxiv_url != base_url:
                seen_targets.add(arxiv_url)
                extracted.append((arxiv_url, f"arXiv:{arxiv_val}", CitationType.ARXIV))

        return extracted

    async def save_citation_links(self, links: List[CitationLink]) -> None:
        """Persist discovered citation links into SQLite."""
        if not links:
            return

        async with aiosqlite.connect(self.db_path) as db:
            for link in links:
                try:
                    await db.execute(
                        """
                        INSERT OR IGNORE INTO document_citations (
                            source_url, target_url, anchor_text, citation_type, depth, discovered_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            link.source_url,
                            link.target_url,
                            link.anchor_text,
                            link.citation_type.value,
                            link.depth,
                            link.discovered_at.isoformat(),
                        ),
                    )
                except Exception as e:
                    logger.debug(f"Error persisting citation link {link.source_url} -> {link.target_url}: {e}")
            await db.commit()

    async def crawl_citation_graph(
        self,
        seed_url: str,
        seed_content: Optional[str] = None,
        max_depth: Optional[int] = None,
        max_pages: Optional[int] = None,
    ) -> CitationGraph:
        """Perform depth-bounded BFS crawl to construct multi-page citation graph."""
        depth_limit = max_depth if max_depth is not None else self.max_depth
        pages_limit = max_pages if max_pages is not None else self.max_pages

        if not self.is_ssrf_safe_url(seed_url):
            raise ValueError(f"Seed URL '{seed_url}' failed SSRF security validation.")

        graph = CitationGraph(root_url=seed_url, max_depth=depth_limit)
        visited_urls: Set[str] = set()
        queue: collections.deque[Tuple[str, int, Optional[str], CitationType]] = collections.deque()
        queue.append((seed_url, 0, None, CitationType.HYPERLINK))

        seed_domain = urllib.parse.urlparse(seed_url).netloc.lower()

        while queue and len(graph.nodes) < pages_limit:
            current_url, current_depth, parent_url, citation_type = queue.popleft()

            if current_url in visited_urls:
                if current_url in graph.nodes and parent_url:
                    if parent_url not in graph.nodes[current_url].parent_urls:
                        graph.nodes[current_url].parent_urls.append(parent_url)
                continue

            visited_urls.add(current_url)

            # Check domain boundary if same_domain_only is enabled
            if self.same_domain_only and current_depth > 0:
                curr_domain = urllib.parse.urlparse(current_url).netloc.lower()
                if curr_domain != seed_domain:
                    continue

            # Fetch or ingest document
            try:
                if current_url == seed_url and seed_content is not None:
                    # Ingest direct seed markdown
                    scraped_doc = ScrapedDocument(
                        url=seed_url,
                        status_code=200,
                        raw_content=seed_content,
                        content_type="text/markdown",
                    )
                    cleaned = self.cleanser.clean_document(scraped_doc)
                    audit = self.sanitizer.audit_content(cleaned.plain_text)
                    ingest_status = IngestionStatus.COMPLETED if audit.is_safe else IngestionStatus.QUARANTINED
                else:
                    ingest_res: IngestionResult = await self.pipeline.ingest_url(current_url)
                    ingest_status = ingest_res.status
                    audit = ingest_res.security_audit
                    # Create ScrapedDocument from sanitized text
                    doc_for_clean = ScrapedDocument(
                        url=current_url,
                        status_code=200,
                        raw_content=audit.sanitized_text or "",
                        content_type="text/markdown",
                    )
                    cleaned = self.cleanser.clean_document(doc_for_clean)
                    if ingest_res.title and not cleaned.title:
                        cleaned.title = ingest_res.title

                node = CitationNode(
                    url=current_url,
                    title=cleaned.title or current_url,
                    depth=current_depth,
                    content_hash=cleaned.content_hash,
                    citation_type=citation_type,
                    parent_urls=[parent_url] if parent_url else [],
                    status=ingest_status,
                    risk_score=audit.risk_score,
                    cleaned_content=cleaned.markdown_content,
                    metadata={"injection_detected": audit.injection_detected},
                )
                graph.nodes[current_url] = node

                # If document is quarantined due to prompt injection, do not crawl children
                if ingest_status == IngestionStatus.QUARANTINED or not audit.is_safe:
                    logger.warning(f"Quarantining unsafe child page '{current_url}'. Skipping child citations.")
                    continue

                # Discover child citations if not at depth limit
                if current_depth < depth_limit:
                    raw_text_to_scan = cleaned.markdown_content or cleaned.plain_text
                    child_citations = self.extract_citations_from_markdown(raw_text_to_scan, base_url=current_url)
                    discovered_links: List[CitationLink] = []

                    for child_url, anchor, c_type in child_citations:
                        link_entry = CitationLink(
                            source_url=current_url,
                            target_url=child_url,
                            anchor_text=anchor,
                            citation_type=c_type,
                            depth=current_depth + 1,
                        )
                        graph.links.append(link_entry)
                        discovered_links.append(link_entry)

                        if child_url not in visited_urls and len(graph.nodes) + len(queue) < pages_limit:
                            queue.append((child_url, current_depth + 1, current_url, c_type))

                    await self.save_citation_links(discovered_links)

            except Exception as e:
                logger.warning(f"Failed crawling URL '{current_url}': {e}")
                node = CitationNode(
                    url=current_url,
                    title=current_url,
                    depth=current_depth,
                    status=IngestionStatus.FAILED,
                    parent_urls=[parent_url] if parent_url else [],
                    metadata={"error": str(e)},
                )
                graph.nodes[current_url] = node

        graph.total_pages = len(graph.nodes)
        return graph

    async def get_citations_for_url(self, url: str) -> List[Dict[str, Any]]:
        """Query citation relationships for a given source URL from SQLite."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT source_url, target_url, anchor_text, citation_type, depth, discovered_at
                FROM document_citations
                WHERE source_url = ?
                ORDER BY depth ASC, id ASC
                """,
                (url,),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
