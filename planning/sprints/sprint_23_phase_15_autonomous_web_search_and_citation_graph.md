# Sprint 23: Autonomous Multi-Engine Web Search, Recursive Citation Crawling & Deep Research Synthesis

## Sprint Metadata
- **Phase:** Phase 15 (Autonomous Web Search, Recursive Crawling & Deep Research Synthesis)
- **Sprint Goal:** Equip NOVA with autonomous multi-engine web searching capabilities (DuckDuckGo Lite, SearXNG, local providers), depth-bounded recursive citation and link graph traversal, and multi-document research synthesis into structured intelligence dossiers with cryptographic source attribution.

---

## User Stories & Acceptance Criteria

### Story 23.1: Multi-Engine Search Provider Abstraction
- **Description:** Implement an extensible search engine provider interface that allows NOVA to query the web autonomously without requiring the user to provide direct URLs.
- **Acceptance Criteria:**
  - `SearchEngineProvider` base class with concrete implementations for `DuckDuckGoSearchProvider` (HTML/lite scraping without paid API keys) and `SearXNGSearchProvider`.
  - Configurable query parameter filtering, safe search, domain exclusions, and rate-limiting per search provider.
  - Returns type-safe `SearchResult` list containing title, URL, snippet, published date, and rank.
  - Automatic fallback to mock or offline index when disconnected.

### Story 23.2: Recursive Citation & Hyperlink Graph Crawler
- **Description:** Implement depth-bounded recursive link and citation traversal to build multi-page document context graphs.
- **Acceptance Criteria:**
  - `RecursiveCitationCrawler` discovers outgoing hyperlinks and academic citations (`[1]`, DOI links, arXiv references) from cleansed Markdown documents.
  - Enforces strict depth bounds (`max_depth=2`), max total pages per mission (`max_pages=10`), and domain boundary isolation.
  - Indexes citation relationships (parent URL $\rightarrow$ child URL) in SQLite table `document_citations`.
  - Integrates with `WebSecuritySanitizer` to ensure all recursively fetched child pages undergo prompt injection and PII screening.

### Story 23.3: Multi-Document Research Synthesizer & Dossier Engine
- **Description:** Synthesize multi-source scraped documents into a unified, coherent research report with grounded source footnotes.
- **Acceptance Criteria:**
  - `MultiDocumentResearchSynthesizer` aggregates chunks from multiple retrieved sources into an executive research dossier.
  - Implements footnote citation markers (`[^1]`) referencing exact source URLs and content hashes.
  - Detects consensus points and discrepancies across distinct web sources.
  - Generates structured Markdown research dossiers saved to `data/research/dossiers/`.

### Story 23.4: Autonomous Search CLI Commands & Mission Integration
- **Description:** Expose autonomous web search, recursive research, and dossier generation through the unified CLI.
- **Acceptance Criteria:**
  - `nova web search "<query>" [--depth 2] [--max-sources 5] [--dossier] [--json]` executes end-to-end multi-engine search, ingestion, and synthesis.
  - Displays formatted search result tables, crawl tree visualizations, and synthesized summaries.
  - Integrates directly into `ResearchMissionRunner` as an autonomous cognitive tool.

---

## Definition of Done (DoD)
- [ ] Pre-Development Test Cases Catalog committed to `docs/testing/test_cases_catalog_sprint_23.md`.
- [ ] Production implementation adhering to `dev-coding-standards` and strict Pydantic schemas.
- [ ] Security audit verifying SSRF protections on discovered links and search query injection defense.
- [ ] 100% green test pass rate on unit and integration test suites without regressions.
- [ ] Quadruple-review sign-offs completed (SDET, Dev Architect, Security Officer, Product Owner).
- [ ] Documentation, API contracts, and PR artifact committed.
