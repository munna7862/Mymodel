# Sprint 21: Pre-Development Test Cases Catalog

## Document Metadata
- **Sprint:** Sprint 21 (Autonomous Web Scraping, Content Cleansing & Security Ingestion Pipeline)
- **Author:** SDET Architect
- **Status:** APPROVED & LOCKED FOR IMPLEMENTATION

---

## 1. Test Architecture & Scope

This catalog outlines test cases for the Phase 14 / Sprint 21 features:
1. `src/nova/scraping/schemas.py` (Pydantic models: `ScrapedDocument`, `CleanedContent`, `SecurityAuditResult`, `DocumentChunk`, `IngestionResult`, `CrawlerConfig`)
2. `src/nova/scraping/crawler.py` (`URLDocumentFetcher`, `RobotsChecker`, `ArxivFetcher`, domain rate-limiting & backoff)
3. `src/nova/scraping/cleanser.py` (`ContentCleanser`, `TextDensityScorer`, Markdown converter, structure extractor)
4. `src/nova/scraping/sanitizer.py` (`WebSecuritySanitizer`, prompt-injection detection, PII scrubber, script neutralizer)
5. `src/nova/scraping/chunker.py` (`SemanticTextChunker`, sliding window tokenization & boundary preservation)
6. `src/nova/scraping/pipeline.py` (`WebIngestionPipeline`, SQLite memory indexing, vector embedding bridge)
7. `src/nova/cli/main.py` (`nova web ingest` CLI subcommand)

---

## 2. Test Cases Specification

### Suite 21.1: Web Crawler & Academic Fetcher (`test_web_crawler.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-21.1.01` | Positive | Fetch valid HTML webpage over HTTP/HTTPS with custom headers. | Returns `ScrapedDocument` containing status 200, raw HTML, headers, content type, and SHA-256 hash. |
| `TC-21.1.02` | Positive | Fetch arXiv research paper abstract and metadata via arXiv API. | Returns `ScrapedDocument` with paper title, authors, abstract, arXiv ID, and PDF download link. |
| `TC-21.1.03` | Positive | Domain rate-limiting enforces minimum inter-request delay. | Consecutive requests to the same domain are paced by the configured delay without exceeding limits. |
| `TC-21.1.04` | Positive | Parse `robots.txt` and respect Disallow / Allow rules. | Disallowed paths return `RobotsExcludedError` or are skipped; allowed paths proceed normally. |
| `TC-21.1.05` | Negative | Handle HTTP 404 (Not Found) and HTTP 403 (Forbidden). | Raises `HTTPFetchError` with appropriate status code and human-readable message without unhandled crashes. |
| `TC-21.1.06` | Negative | Handle HTTP 429 (Too Many Requests) and HTTP 503 with exponential backoff. | Retries request up to `max_retries` with backoff; raises error if all retries exhausted. |
| `TC-21.1.07` | Boundary | Network timeout exceeding configured threshold. | Catches timeout cleanly, raises `FetchTimeoutError`, and leaves no dangling HTTP connections. |
| `TC-21.1.08` | Security | Reject SSRF attempts (e.g. `http://127.0.0.1`, `http://localhost`, `file:///etc/passwd`). | Raises `SecurityValidationError` when private/loopback IP or non-HTTP scheme is requested. |

---

### Suite 21.2: Content Cleanser & Boilerplate Stripper (`test_content_cleanser.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-21.2.01` | Positive | Clean rich HTML document containing headings, paragraphs, and lists into structured Markdown. | Markdown preserves `#`, `##`, `*`, `1.` hierarchies with normalized whitespace. |
| `TC-21.2.02` | Positive | Strip boilerplate elements (`<nav>`, `<header>`, `<footer>`, `<aside>`, `<script>`, `<style>`, ads, cookie banners). | Boilerplate removed; core article text retained. |
| `TC-21.2.03` | Positive | Preserve formatted code blocks (`<pre><code>`) and HTML tables into Markdown tables. | Fenced code blocks ```` ``` ```` and valid `| col1 | col2 |` tables cleanly preserved. |
| `TC-21.2.04` | Positive | Text-density scoring prunes low-density link lists and sidebar widgets. | Blocks with low text-to-tag ratio (< threshold) are pruned; high-density semantic paragraphs retained. |
| `TC-21.2.05` | Boundary | Empty HTML document or document with only whitespace. | Returns empty `CleanedContent` with length 0 and empty title without error. |
| `TC-21.2.06` | Boundary | Malformed HTML with unclosed tags and broken nesting. | Robust parsing handles broken HTML gracefully using parser recovery. |

---

### Suite 21.3: Web Security Sanitizer & Prompt-Injection Shield (`test_security_sanitizer.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-21.3.01` | Positive | Sanitize benign technical documentation containing normal text. | `is_safe=True`, `risk_score=0.0`, text returned unaltered with zero false positives. |
| `TC-21.3.02` | Positive | Detect and neutralize direct prompt injection ("ignore previous instructions", "system override"). | `injection_detected=True`, high risk score assigned, adversarial instructions flagged and neutralized. |
| `TC-21.3.03` | Positive | Detect hidden jailbreak markers (`[SYSTEM]`, `<<SYS>>`, `[INST]`, "you are now DAN"). | Flagged as high-risk prompt injection and quarantined. |
| `TC-21.3.04` | Positive | PII scrubbing for emails, phone numbers, and API keys. | Replaces sensitive patterns with `[REDACTED_EMAIL]`, `[REDACTED_PHONE]`, `[REDACTED_API_KEY]`. |
| `TC-21.3.05` | Boundary | Strip dangerous script tags, `javascript:` URLs, and unescaped event handlers (`onload=`, `onerror=`). | Neutralizes execution vectors while retaining plain text content. |
| `TC-21.3.06` | Boundary | Unicode homoglyphs and zero-width spaces used for prompt obfuscation. | Text normalized and invisible control characters stripped. |

---

### Suite 21.4: Semantic Text Chunker & Memory Storage (`test_semantic_chunker.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-21.4.01` | Positive | Chunk long markdown document with sliding window (512 tokens, 64 token overlap). | Generates list of `DocumentChunk` objects with sequential indices and overlapping spans. |
| `TC-21.4.02` | Positive | Chunking preserves paragraph and sentence boundaries without mid-word cuts. | Chunks break cleanly on paragraph double-newlines or sentence periods. |
| `TC-21.4.03` | Boundary | Document shorter than single chunk size (e.g. 100 tokens). | Produces exactly 1 chunk containing full document with `chunk_index=0`, `total_chunks=1`. |
| `TC-21.4.04` | Positive | Compute cryptographic SHA-256 hash and metadata for each chunk. | Each chunk contains valid SHA-256 hash of its text and start/end character offsets. |

---

### Suite 21.5: Web Ingestion Pipeline & CLI Integration (`test_web_ingestion_pipeline.py` / `test_cli_web_ingest.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-21.5.01` | Positive | End-to-end ingestion pipeline: fetch URL $\rightarrow$ clean $\rightarrow$ sanitize $\rightarrow$ chunk $\rightarrow$ index in SQLite. | Document and all chunks indexed into `nova_memory.db` with origin URL provenance and status `completed`. |
| `TC-21.5.02` | Positive | Ingestion deduplication when fetching existing content hash. | Recognizes identical SHA-256, skips redundant indexing unless `force_refresh=True`. |
| `TC-21.5.03` | Positive | Pipeline integration with `CPUVectorStore` to index embeddings. | All generated chunks have vector embeddings added to the active memory index. |
| `TC-21.5.04` | Negative | Pipeline handling when fetched content fails security check. | Quarantines document, logs security warning, and aborts indexing into active knowledge base. |
| `TC-21.5.05` | Positive | Execute CLI command `nova web ingest <url>`. | CLI fetches, cleans, sanitizes, indexes document, and prints summary table. |
| `TC-21.5.06` | Positive | Execute CLI command `nova web ingest <url> --json`. | Prints structured JSON payload conforming to `IngestionResult`. |

---

## 3. Quality Gate Sign-Off Criteria
1. 100% of test cases implemented and passing without flaky behavior.
2. Zero regressions across the 442 existing test cases.
3. Strict Pydantic type annotations and boundary validation across all scraping modules.
