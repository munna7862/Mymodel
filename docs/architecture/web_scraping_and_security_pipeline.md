# Web Scraping, Content Cleansing & Security Ingestion Architecture

## 1. Architectural Overview

Project NOVA's Web Scraping and Ingestion Subsystem (Phase 14 / Sprint 21) enables autonomous ingestion of raw web pages, technical articles, and academic papers (arXiv), transforming unstructured HTML into sanitized, semantic Markdown knowledge chunks stored in SQLite and indexed into vector memory.

```mermaid
flowchart TD
    A[Target URL / arXiv Query] --> B[URLDocumentFetcher / ArxivFetcher]
    B -->|SSRF Check & robots.txt| C[Raw Scraped Document]
    C --> D[ContentCleanser & TextDensityScorer]
    D -->|Boilerplate Stripped & Converted to MD| E[CleanedContent]
    E --> F[WebSecuritySanitizer]
    F -->|Injection Check, PII Scrub & XSS Strip| G{Risk Score < 0.70?}
    G -- No --> H[Quarantine Store & Warning Log]
    G -- Yes --> I[SemanticTextChunker]
    I -->|Sliding Window 512/64 Overlap| J[Document Chunks]
    J --> K[(SQLite: nova_memory.db)]
    J --> L[CPUVectorStore Embedding Index]
```

---

## 2. Core Modules & Responsibilities

### `URLDocumentFetcher` & `RobotsChecker` (`src/nova/scraping/crawler.py`)
- Asynchronous HTTP/HTTPS client with configurable timeouts, retries, and exponential backoff (on 429, 500, 502, 503, 504).
- Enforces strict SSRF protections: blocks loopback (`127.0.0.1`, `localhost`), link-local (`169.254.169.254`), private IP subnets (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), and non-HTTP protocols (`file://`, `ftp://`).
- Respects `robots.txt` disallow/allow rules and provides per-domain request rate-limiting.
- Native `ArxivFetcher` for academic paper metadata and abstract parsing from the official arXiv Atom XML API.

### `ContentCleanser` (`src/nova/scraping/cleanser.py`)
- Converts raw HTML into clean GitHub-flavored Markdown.
- Strips advertising noise, navigation headers/footers, dialog popups, and cookie consent banners.
- Preserves code snippets (`<pre><code>` $\rightarrow$ fenced blocks), HTML tables ($\rightarrow$ Markdown tables), lists, blockquotes, and LaTeX math annotations.
- Employs `TextDensityScorer` (text-to-tag and link density ratio) to prune navigation clusters.

### `WebSecuritySanitizer` (`src/nova/scraping/sanitizer.py`)
- Defends against indirect prompt injection vectors embedded in web text:
  - Direct instruction overrides ("ignore previous instructions", "system override", "disregard prior constraints").
  - Role-switching and jailbreak keywords ("you are now DAN", "developer mode active").
  - Chat template tokens (`[SYSTEM]`, `<<SYS>>`, `<|im_start|>`, `<|im_end|>`, `[INST]`).
- Scrubs Personally Identifiable Information (PII) including emails, phone numbers, OpenAI/Anthropic/GitHub API keys, and Bearer tokens.
- Strips dangerous JavaScript schemes (`javascript:`, `data:text/html`), event handlers (`onerror=`, `onload=`), and zero-width unicode characters.

### `SemanticTextChunker` (`src/nova/scraping/chunker.py`)
- Splits long documents into sliding-window chunks (default 512 tokens with 64-token overlap).
- Preserves natural semantic boundaries (Markdown headings, paragraph breaks `\n\n`, and sentence punctuation) rather than slicing mid-word.
- Generates cryptographic SHA-256 hashes and character offsets for every chunk.

### `WebIngestionPipeline` (`src/nova/scraping/pipeline.py`)
- Orchestrates the full lifecycle from acquisition to persistence.
- Maintains SQLite tables (`scraped_documents` and `document_chunks`) in `data/memory/nova_memory.db` with WAL mode and foreign key cascades.
- Deduplicates documents by cryptographic SHA-256 hash.
- Indexes chunk embeddings into `CPUVectorStore` for hybrid retrieval.

---

## 3. Database Schema Delta

```sql
CREATE TABLE IF NOT EXISTS scraped_documents (
    url TEXT PRIMARY KEY,
    title TEXT,
    content_hash TEXT,
    raw_char_count INTEGER,
    cleaned_char_count INTEGER,
    status TEXT,
    source_type TEXT,
    risk_score REAL,
    fetched_at TEXT,
    metadata_json TEXT
);

CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id TEXT PRIMARY KEY,
    document_url TEXT,
    chunk_index INTEGER,
    total_chunks INTEGER,
    text TEXT,
    token_count INTEGER,
    chunk_hash TEXT,
    created_at TEXT,
    FOREIGN KEY(document_url) REFERENCES scraped_documents(url) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunks_doc_url ON document_chunks(document_url);
CREATE INDEX IF NOT EXISTS idx_scraped_hash ON scraped_documents(content_hash);
```
