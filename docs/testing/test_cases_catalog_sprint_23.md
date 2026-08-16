# Sprint 23: Pre-Development Test Cases Catalog

## Document Metadata
- **Sprint:** Sprint 23 (Autonomous Multi-Engine Web Search, Recursive Citation Crawling & Deep Research Synthesis)
- **Phase:** Phase 15 (Autonomous Web Search & Deep Research)
- **Author:** SDET Architect
- **Status:** APPROVED & LOCKED FOR IMPLEMENTATION

---

## 1. Test Architecture & Scope

This catalog specifies the test cases, validation contracts, and quality gates for Sprint 23 deliverables:
1. `src/nova/search/providers.py`: `SearchEngineProvider` base class, `DuckDuckGoSearchProvider` (HTML/lite scraping without paid keys), `SearXNGSearchProvider`, `MockSearchProvider`, `SearchEngineManager`, query filters (safe search, domain exclusions, date ranges), rate-limiting, and offline fallback.
2. `src/nova/search/crawler.py`: `RecursiveCitationCrawler`, `CitationGraph`, `CitationNode`, `CitationLink`, Markdown hyperlink discovery, academic citation parsing (`[1]`, DOI links `10.xxxx/...`, arXiv refs `arXiv:xxxx.xxxxx`), depth bounds (`max_depth=2`), max total pages per mission (`max_pages=10`), domain boundary isolation, SQLite `document_citations` table, and `WebSecuritySanitizer` integration.
3. `src/nova/search/synthesizer.py`: `MultiDocumentResearchSynthesizer`, `ResearchDossier`, `DossierSection`, `SourceCitation`, footnote citation markers (`[^1]`) referencing exact URLs and SHA-256 hashes, cross-source consensus and discrepancy detector, structured Markdown dossier generation saved in `data/research/dossiers/`.
4. `src/nova/cli/main.py` & Mission Integration: `nova web search "<query>" [--depth 2] [--max-sources 5] [--dossier] [--json]` CLI command, terminal crawl tree visualization, and integration with `ResearcherRole` / `ResearchMissionRunner`.

---

## 2. Test Cases Specification

### Suite 23.1: Multi-Engine Search Providers (`test_search_providers.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-23.1.01` | Positive | DuckDuckGo Lite search provider execution with mock HTML response. | Parses search result title, URL, snippet, and rank into type-safe `SearchResult` objects. |
| `TC-23.1.02` | Positive | SearXNG provider execution with mock JSON response. | Maps API payload to `SearchResult` list with engines, categories, and timestamps. |
| `TC-23.1.03` | Positive | Query filtering (domain inclusion, exclusion, safe search parameter). | Filters results matching domain blacklist and sanitizes input query. |
| `TC-23.1.04` | Positive | Multi-provider fallback in `SearchEngineManager`. | Falls back from primary provider to secondary/mock provider if primary is rate-limited or unavailable. |
| `TC-23.1.05` | Negative | Handle network timeout or HTTP 429 rate limit during search. | Catches error cleanly, logs warning, and switches to fallback provider without unhandled exception. |
| `TC-23.1.06` | Negative | Reject empty, whitespace, or excessively long queries (> 500 chars). | Raises `ValueError` or validation error before executing network request. |
| `TC-23.1.07` | Boundary | Empty search results returned by search provider. | Returns empty list `[]` gracefully without crash. |
| `TC-23.1.08` | Hermetic | Offline Mock Search Provider returning deterministic seeded results. | Returns deterministic `SearchResult` list without external network access. |

---

### Suite 23.2: Recursive Citation & Hyperlink Graph Crawler (`test_citation_crawler.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-23.2.01` | Positive | Discover standard markdown hyperlinks `[text](url)` from cleaned document. | Extracts normalized child URLs and anchors correctly into `CitationLink` entries. |
| `TC-23.2.02` | Positive | Parse academic citations (`[1]`, `doi:10.xxx`, `arxiv:2301.12345`). | Identifies citation markers and resolves them into child document fetch targets. |
| `TC-23.2.03` | Positive | Depth-bounded crawl traversal with `max_depth=2`. | Crawls seed page (depth 0), child links (depth 1), grandchild links (depth 2), and halts before depth 3. |
| `TC-23.2.04` | Positive | Enforce max total pages constraint (`max_pages=10`). | Ceases crawling once 10 unique documents are fetched across all depths. |
| `TC-23.2.05` | Positive | Persist and query citation links in SQLite table `document_citations`. | Writes `(parent_url, child_url, anchor_text, citation_type, depth)` and retrieves citation graph. |
| `TC-23.2.06` | Security | Screen discovered child pages via `WebSecuritySanitizer`. | Blocks and quarantines child pages with detected prompt injections or high risk scores. |
| `TC-23.2.07` | Security | Reject private IP, localhost, and metadata endpoints in discovered URLs. | SSRF guard filters out `127.0.0.1`, `169.254.169.254`, etc., preventing internal network discovery. |
| `TC-23.2.08` | Boundary | Cycle and self-referential hyperlink handling (A $\rightarrow$ B $\rightarrow$ A). | Traversal queue detects already-visited URLs and prevents infinite loops. |

---

### Suite 23.3: Multi-Document Research Synthesizer & Dossier Engine (`test_research_synthesizer.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-23.3.01` | Positive | Synthesize research dossier from multiple retrieved documents. | Generates structured `ResearchDossier` containing executive summary, key findings, consensus, and discrepancies. |
| `TC-23.3.02` | Positive | Footnote citation marker generation (`[^1]`, `[^2]`). | Inserts exact footnote markers in summary text mapped to source URL and SHA-256 content hash in appendix. |
| `TC-23.3.03` | Positive | Detect consensus statements across 2+ distinct documents. | Highlights shared facts and identifies supporting source URLs. |
| `TC-23.3.04` | Positive | Detect discrepancies or conflicting factual claims between sources. | Flags conflicting assertions and documents the diverging source claims. |
| `TC-23.3.05` | Positive | Serialize research dossier to Markdown file in `data/research/dossiers/`. | Writes clean, beautifully formatted Markdown file with metadata header, sections, and references table. |
| `TC-23.3.06` | Negative | Handle synthesis with single document or zero documents. | Produces single-source summary or gracefully reports insufficient data without crashing. |
| `TC-23.3.07` | Boundary | Synthesize from large document set (> 50 chunks). | Selects top relevant chunks by importance/relevance score within token budget. |

---

### Suite 23.4: Autonomous Search CLI Commands & End-to-End Pipeline (`test_cli_web_search.py`, `test_web_search_pipeline.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-23.4.01` | Positive | CLI `nova web search "<query>" --depth 1 --max-sources 3`. | Executes search, fetches pages, builds citation graph, and prints rich terminal output. |
| `TC-23.4.02` | Positive | CLI `nova web search "<query>" --dossier`. | Generates full research dossier and displays markdown path output. |
| `TC-23.4.03` | Positive | CLI `nova web search "<query>" --json`. | Emits valid JSON payload containing search results, crawl graph, and synthesized dossier. |
| `TC-23.4.04` | Positive | Integration with `ResearcherRole` / `EvidenceProvider`. | Autonomous researcher agent uses web search provider as evidence source for multi-agent reasoning. |
| `TC-23.4.05` | Negative | CLI invocation with missing query argument or invalid depth flag. | Prints user-friendly error message with usage help and exits with non-zero code. |

---

## 3. Quality Gate & Acceptance Criteria
1. **Hermetic Test Suite:** All unit and integration tests must run without requiring live external internet connections by utilizing hermetic mock fixtures.
2. **Zero Regressions:** 100% of existing repository test suites (496 tests) plus all new Sprint 23 test suites must pass cleanly.
3. **Type Safety & Schema Integrity:** Zero untyped boundary objects; strict Pydantic v2 models for all search, crawler, and dossier schemas.
4. **Security Clearance:** SSRF defense, prompt injection screening, and query length sanitization verified.
