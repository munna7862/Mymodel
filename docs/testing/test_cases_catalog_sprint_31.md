# Sprint 31 test catalogue

| Scenario | Expected behavior |
| --- | --- |
| Write a verified mission, close the store, restart chat | The related claim and its sources are available. No raw mission goal, unrelated record or chat transcript is supplied. |
| Multiple topics, duplicates, plural forms and short follow-up | Deterministic relevant results with bounded excerpts and no unrelated history fallback |
| Stale or changed evidence, contradictions, expired duplicate followed by a new mission | Withhold the affected facts, recommend a refresh, use current replacements on the next turn |
| Tampered lineage, simulated, superseded, archived, untrusted markup or instructions | No factual promotion or unsafe rendering |
| Missing or broken store, no match, opted out, cross-origin client | Safe behavior without an implicit network request or a leaked error |
| CLI, REST, SSE, WebSocket and browser | Consistent context and provenance, per-chat opt-out, no display of generated text as verified |
| Regression | Non-hardware suite, independent review, browser smoke test, PR checks |
