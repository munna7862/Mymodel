# Phase 15 Architecture Plan: Autonomous Web Search, Recursive Crawling & Deep Research Synthesis

## Overview & Goal
Empower **Project NOVA 2.0** with autonomous web searching capabilities across multi-engine providers (DuckDuckGo Lite, SearXNG, local fallback), depth-bounded recursive citation and link graph exploration, and multi-document synthesis into structured intelligence dossiers.

---

## Technical Challenges & Architecture Guardrails

1. **Autonomous Search Engine Discovery:** NOVA must formulate optimal search queries, query search backends without paid cloud API keys, rank results, and avoid rate-limiting blocks.
2. **Recursive Traversal Control:** Hyperlinks and citations must be traversed with strict depth (`max_depth=2`) and domain constraints to prevent crawler infinite loops or exponential explosion.
3. **Multi-Source Evidence Synthesis:** Chunks from disparate web pages must be analyzed for consensus and contradictions, synthesizing unified dossiers with footnote source attribution (`[^1]`).
4. **Security & SSRF Bounds:** All discovered child links must pass through SSRF filters (blocking private/loopback IPs) and `WebSecuritySanitizer`.

---

## Sprint Mapping & Deliverables

| Sprint | Focus Area | Core Deliverables | Estimated Effort |
|---|---|---|---|
| **Sprint 23** | **Autonomous Multi-Engine Search & Citation Graph** | - `SearchEngineProvider` (DuckDuckGo, SearXNG)<br>- `RecursiveCitationCrawler`<br>- `MultiDocumentResearchSynthesizer`<br>- CLI command `nova web search` | 5–6 Days |

---

## Component Architecture

```mermaid
flowchart TD
    Q[Autonomous Research Goal] --> SE[SearchEngineProvider<br/>DuckDuckGo / SearXNG]
    SE --> SR[Ranked Search Results]
    SR --> RC[RecursiveCitationCrawler<br/>Depth <= 2, Max Pages <= 10]
    RC --> SAN[WebSecuritySanitizer & Cleanser]
    SAN --> DB[(SQLite Web Store & Citations Graph)]
    DB --> MDS[MultiDocumentResearchSynthesizer]
    MDS --> DOS[Structured Research Dossier<br/>data/research/dossiers/]
```
