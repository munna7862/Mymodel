# feat(search): Sprint 23 - Autonomous Multi-Engine Web Search, Recursive Citation Crawling & Deep Research Synthesis

## Summary of Changes

Sprint 23 delivers autonomous multi-engine web search, depth-bounded recursive citation and link graph traversal, and multi-document intelligence dossier synthesis with cryptographic source attribution for Project NOVA:

### 1. Multi-Engine Search Provider Abstraction (`src/nova/search/providers.py`)
- Extensible `SearchEngineProvider` protocol with concrete implementations:
  - `DuckDuckGoSearchProvider`: Free HTML/Lite scraper with redirect un-wrapping, HTML entity cleansing, and rate-limiting.
  - `SearXNGSearchProvider`: JSON meta-search client for self-hosted or public SearXNG instances.
  - `MockSearchProvider`: Hermetic offline mock provider with deterministic seeded outputs.
- `SearchEngineManager`: Cascading fallback orchestrator ensuring zero failure on HTTP 429 rate-limits or network timeouts.
- Query filtering for domain allowlists, domain blocklists, time ranges, and safe search levels.

### 2. Recursive Citation & Hyperlink Graph Crawler (`src/nova/search/crawler.py`)
- Depth-bounded (`max_depth=2`) and page-bounded (`max_pages=10`) BFS crawler.
- Discovers standard Markdown hyperlinks `[text](url)` and academic identifiers (`[1]`, DOI `10.xxxx/...`, arXiv `arXiv:xxxx.xxxxx`).
- SSRF protection layer blocking loopbacks (`127.0.0.1`), private subnets (`10.0.0.0/8`, `192.168.0.0/16`, `172.16.0.0/12`), and cloud metadata endpoints (`169.254.169.254`).
- SQLite persistence of directed graph edges in `document_citations` table.
- Integration with `WebSecuritySanitizer` for prompt injection quarantine on all discovered child documents.

### 3. Multi-Document Research Synthesizer & Dossier Engine (`src/nova/search/synthesizer.py`)
- Synthesizes findings across multiple retrieved documents into structured intelligence dossiers.
- Generates cryptographically anchored footnote citations (`[^1]`) referencing canonical URLs and SHA-256 hashes.
- Detects cross-source consensus statements ($\ge 2$ supporting references) and conflicting assertions/discrepancies.
- Persists structured Markdown dossiers to `data/research/dossiers/`.

### 4. Autonomous Search CLI Commands & Agent Integration (`src/nova/cli/main.py`, `src/nova/agents/researcher.py`)
- CLI command `nova web search "<query>" [--depth 2] [--max-sources 5] [--provider auto/duckduckgo/searxng/mock] [--dossier] [--json] [--no-crawl]`.
- Rich terminal tables, crawl traversal logs, and JSON export.
- `WebSearchEvidenceProvider` integration into `ResearcherRole` for autonomous multi-agent cognitive missions.

---

## Quadruple-Review Quality Gates & Sign-Offs

- [x] **Dev Architect Technical Code Acceptance Review:** PASSED
- [x] **Security & AI Safety Officer Audit:** PASSED (0 vulnerabilities, SSRF & injection defenses verified)
- [x] **SDET Architect Quality Gate Review:** PASSED (21/21 Sprint tests green, 517/517 full suite green)
- [x] **Product Owner Acceptance Review:** PASSED & RELEASE AUTHORIZED

---

## Verification Evidence
```bash
uv run pytest -q
517 passed, 2 warnings in 41.16s
```
