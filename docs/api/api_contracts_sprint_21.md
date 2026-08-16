# Sprint 21: API Contracts & Interface Specifications

## Metadata
- **Sprint:** Sprint 21 (Autonomous Web Scraping, Content Cleansing & Security Ingestion Pipeline)
- **Status:** APPROVED & LOCKED FOR RELEASE

---

## 1. Domain Schemas (`nova.scraping.schemas`)

### `ScrapedDocument`
```python
class ScrapedDocument(BaseModel):
    url: str
    status_code: int
    headers: Dict[str, str] = Field(default_factory=dict)
    raw_content: str
    content_type: str = "text/html"
    content_hash: str = Field(default="")
    source_type: str = "web_page"  # or "arxiv_paper"
    fetched_at: datetime = Field(default_factory=_utc_now)
    metadata: Dict[str, Any] = Field(default_factory=dict)
```

### `CleanedContent`
```python
class CleanedContent(BaseModel):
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
```

### `SecurityAuditResult`
```python
class SecurityAuditResult(BaseModel):
    is_safe: bool = True
    risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    injection_detected: bool = False
    detected_patterns: List[str] = Field(default_factory=list)
    pii_redacted_count: int = 0
    sanitized_text: str = ""
    audit_warnings: List[str] = Field(default_factory=list)
```

### `DocumentChunk`
```python
class DocumentChunk(BaseModel):
    chunk_id: str
    document_url: str
    chunk_index: int
    total_chunks: int
    text: str
    token_count: int
    char_start: int
    char_end: int
    chunk_hash: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
```

### `IngestionResult`
```python
class IngestionResult(BaseModel):
    document_id: str
    url: str
    title: str
    status: IngestionStatus  # COMPLETED | QUARANTINED | SKIPPED | FAILED
    chunks_count: int = 0
    total_tokens: int = 0
    security_audit: SecurityAuditResult = Field(default_factory=SecurityAuditResult)
    content_hash: str = ""
    duration_seconds: float = 0.0
    error_message: Optional[str] = None
```

---

## 2. CLI Interface Contracts

### Command: `nova web ingest <target>`
- **Usage:**
  ```bash
  nova web ingest "https://example.com/article" [--force] [--chunk-size 512] [--overlap 64] [--json]
  nova web ingest "quantum computing" --arxiv [--json]
  nova web ingest "2301.07041" --arxiv [--json]
  ```
- **Standard Output Sample:**
  ```text
  ======================================================================
   WEB INGESTION REPORT: 8f042c12-32a1-4321-9988-aabbccddeeff
   Target URL / Topic: https://example.com/article
   Title:             Introduction to Deep Learning
   Status:            COMPLETED
   Chunks Generated:  4 (1820 total tokens)
   Risk Score:        0.00 (Safe: True)
   PII Scrubbed:      0 entities
   Execution Time:    0.42s
  ======================================================================
  ```
- **JSON Output Sample (`--json`):**
  ```json
  {
    "document_id": "8f042c12-32a1-4321-9988-aabbccddeeff",
    "url": "https://example.com/article",
    "title": "Introduction to Deep Learning",
    "status": "completed",
    "chunks_count": 4,
    "total_tokens": 1820,
    "security_audit": {
      "is_safe": true,
      "risk_score": 0.0,
      "injection_detected": false,
      "detected_patterns": [],
      "pii_redacted_count": 0,
      "sanitized_text": "# Introduction to Deep Learning\n\n...",
      "audit_warnings": []
    },
    "content_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "duration_seconds": 0.42,
    "error_message": null
  }
  ```

### Command: `nova web list`
- **Usage:**
  ```bash
  nova web list [--limit 20] [--json]
  ```
- **Standard Output Sample:**
  ```text
  Found 2 ingested web documents in data/memory/nova_memory.db:
  --------------------------------------------------------------------------------
  TITLE                               | STATUS      | CHARS    | URL
  --------------------------------------------------------------------------------
  Attention Is All You Need           | COMPLETED   | 14200    | http://arxiv.org/abs/1706.03762
  Python Async Best Practices         | COMPLETED   | 6850     | https://example.com/python-async
  --------------------------------------------------------------------------------
  ```
