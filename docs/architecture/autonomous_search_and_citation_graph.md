# Autonomous Multi-Engine Search, Recursive Citation Crawling & Dossier Architecture

## 1. System Overview

Sprint 23 equips NOVA with autonomous multi-engine web search, recursive hyperlink and citation context crawling, and multi-document intelligence synthesis.

```mermaid
graph TD
    UserQuery[User Inquiry / Mission Goal] --> SearchManager[SearchEngineManager]
    SearchManager --> DDG[DuckDuckGo Provider]
    SearchManager --> SearXNG[SearXNG Provider]
    SearchManager --> Mock[Hermetic Mock Provider]
    
    DDG --> SearchResults[Normalized SearchResults]
    SearXNG --> SearchResults
    Mock --> SearchResults
    
    SearchResults --> Crawler[RecursiveCitationCrawler]
    Crawler --> Sanitizer[WebSecuritySanitizer]
    Crawler --> DB[(SQLite: document_citations)]
    Crawler --> CitationGraph[Context & Citation Graph]
    
    CitationGraph --> Synthesizer[MultiDocumentResearchSynthesizer]
    Synthesizer --> Footnotes[Cryptographic Footnote Attributor]
    Synthesizer --> Consensus[Consensus & Discrepancy Detector]
    Synthesizer --> Dossier[Markdown Research Dossier: data/research/dossiers/]
```

## 2. Key Subsystems

### A. Search Engine Provider Abstraction
- Unified `SearchEngineProvider` protocol with polymorphic implementations (`DuckDuckGoSearchProvider`, `SearXNGSearchProvider`, `MockSearchProvider`).
- Automatic fallback cascade in `SearchEngineManager` ensures mission continuity when providers hit rate limits (HTTP 429) or connection timeouts.
- Query sanitization, domain allow/blocklist filtering, and safe search enforcement.

### B. Recursive Citation Graph Crawler
- BFS traversal across discovered Markdown links `[text](url)` and academic identifiers (`[1]`, `doi:10.xxxx`, `arxiv:xxxx.xxxxx`).
- Strict depth bound (`max_depth=2`) and page limits (`max_pages=10`).
- SSRF filtering eliminates private IP spaces (`10.0.0.0/8`, `192.168.0.0/16`, `172.16.0.0/12`), loopbacks (`127.0.0.1`), and cloud metadata services (`169.254.169.254`).
- Document citation edges persisted in SQLite `document_citations`.

### C. Multi-Document Research Synthesizer
- Aggregates multi-source cleaned content chunks into a structured executive dossier.
- Inserts inline footnote markers (`[^1]`, `[^2]`) mapped to canonical source URLs and SHA-256 content hashes.
- Cross-source consensus discovery and discrepancy detection.
- Structured Markdown report persistence in `data/research/dossiers/`.
