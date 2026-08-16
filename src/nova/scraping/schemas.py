"""Domain schemas and data contracts for Nova Web Scraping & Ingestion Pipeline."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class IngestionStatus(str, Enum):
    COMPLETED = "completed"
    QUARANTINED = "quarantined"
    SKIPPED = "skipped"
    FAILED = "failed"


class CrawlerConfig(BaseModel):
    """Configuration for URL Document Fetcher and Crawler."""
    user_agent: str = Field(
        default="NovaBot/2.0 (+https://github.com/munna7862/Mymodel)",
        description="User-Agent string for HTTP requests",
    )
    timeout_seconds: float = Field(default=10.0, ge=0.001, le=60.0)
    max_retries: int = Field(default=3, ge=0, le=10)
    backoff_factor: float = Field(default=1.5, ge=1.0, le=5.0)

    rate_limit_per_domain_seconds: float = Field(default=1.0, ge=0.0)
    disallow_private_ips: bool = Field(default=True)
    respect_robots_txt: bool = Field(default=True)
    max_content_length_bytes: int = Field(default=10 * 1024 * 1024)  # 10MB default cap


class ScrapedDocument(BaseModel):
    """Raw scraped document payload."""
    url: str
    status_code: int
    headers: Dict[str, str] = Field(default_factory=dict)
    raw_content: str
    content_type: str = "text/html"
    content_hash: str = Field(default="")
    source_type: str = "web_page"
    fetched_at: datetime = Field(default_factory=_utc_now)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        if not self.content_hash and self.raw_content:
            self.content_hash = hashlib.sha256(self.raw_content.encode("utf-8")).hexdigest()


class HeadingItem(BaseModel):
    level: int
    text: str


class LinkItem(BaseModel):
    url: str
    text: str


class CleanedContent(BaseModel):
    """Structured cleaned document and converted Markdown content."""
    url: str
    title: str = ""
    markdown_content: str
    plain_text: str
    extracted_headings: List[HeadingItem] = Field(default_factory=list)
    extracted_links: List[LinkItem] = Field(default_factory=list)
    text_density_score: float = 1.0
    raw_char_count: int = 0
    cleaned_char_count: int = 0
    content_hash: str = Field(default="")

    def model_post_init(self, __context: Any) -> None:
        if not self.content_hash and self.plain_text:
            self.content_hash = hashlib.sha256(self.plain_text.encode("utf-8")).hexdigest()


class SecurityAuditResult(BaseModel):
    """Outcome of web security sanitization and prompt injection checks."""
    is_safe: bool = True
    risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    injection_detected: bool = False
    detected_patterns: List[str] = Field(default_factory=list)
    pii_redacted_count: int = 0
    sanitized_text: str = ""
    audit_warnings: List[str] = Field(default_factory=list)


class DocumentChunk(BaseModel):
    """Semantic sliding-window document chunk."""
    chunk_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    document_url: str
    chunk_index: int
    total_chunks: int
    text: str
    token_count: int
    char_start: int
    char_end: int
    chunk_hash: str = Field(default="")
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        if not self.chunk_hash and self.text:
            self.chunk_hash = hashlib.sha256(self.text.encode("utf-8")).hexdigest()


class IngestionResult(BaseModel):
    """Result of end-to-end web document scraping and ingestion."""
    document_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    url: str
    title: str
    status: IngestionStatus = IngestionStatus.COMPLETED
    chunks_count: int = 0
    total_tokens: int = 0
    security_audit: SecurityAuditResult = Field(default_factory=SecurityAuditResult)
    content_hash: str = ""
    duration_seconds: float = 0.0
    error_message: Optional[str] = None
