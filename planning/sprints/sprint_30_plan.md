# Sprint 30 | Autonomous live research

Build on merged PR 37. Keep the current local model, free search providers, sequential requests, 6 GB VRAM and 16 GB RAM target. Do not train or deploy a model.

| Story | Acceptance criteria |
| --- | --- |
| 30.1 As an operator I control internet use | Default CLI, API and dashboard missions stay offline. A server switch and a per-mission choice are required for online API use. Preview, mock generations and denied tools cannot search. |
| 30.2 As a researcher I can fill evidence gaps | Try local sources first. When needed, use DuckDuckGo or operator-configured SearXNG. Split complex goals into focused queries and search again for missing or disputed evidence. Send only goal-derived queries. |
| 30.3 As a reader I can trust the sources | Never substitute simulated results for live searches. Fetch actual documents, validate destinations, honor robots rules, sanitize content and keep untrusted pages out of the shared index. Snippets cannot verify a claim. |
| 30.4 As a learner I want corroborated conclusions | Reuse Sprint 29 verification and memory/curation checks. Preserve citation numbers, source identity and original disagreements across revisions. Failure or cancellation cannot promote unsupported data. |
| 30.5 As an operator I can inspect and stop work | Cap search calls, pages, redirects, bytes, network time and generation rounds. Show queries, visited URLs, outcomes and verification progress in dashboard and reports. |
| 30.6 As a maintainer I can measure quality | Run repeatable offline benchmarks for retrieval, citation accuracy and verification coverage. Test degraded connectivity, unsafe input and cancellation. Require independent review, full regression, dashboard validation and green CI before human merge. |

## Refinement after provider testing

DuckDuckGo returned HTTP 202 without usable results and no SearXNG instance was configured. Support an explicit Crossref option for scholarly searches using its public works API. Only follow primary publisher URLs and verify the independently fetched passages. Never silently change providers or use catalogue metadata as evidence. Confirm discovery, page inspection and safe handling of insufficient evidence with a live public query.
