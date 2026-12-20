# Sprint 30 acceptance report

## Review and regression

The first seven mission tests failed on the baseline before implementation. The independent technical and security review requested changes at 4c1ae7b. Regression cases now cover read-only registry policies, wildcard robots exclusions, late conflicts, cancellation status and cached list isolation. The reviewer approved the fixes at 9e6be1f and the final code through 169a113, including the optional Crossref adapter.

The locked Windows run of `uv run --locked python -m pytest -q -m "not hardware"` passed 734 tests, up from 683. Eight hardware cases were excluded and five deprecation warnings remain. Both edited JS modules passed Node syntax checks. No new model, paid service or runtime dependency was installed.

## Reproducible benchmark

Run `uv run --locked python -m pytest -q -s tests/integration/test_live_research_benchmark.py` from the repository root. Six scripted missions include corroboration, a second search, a late contradiction, injected instructions, a distractor, unsupported references and mixed coverage.

| Measure | Observed |
| --- | --- |
| Relevant documents accepted | 13 of 13 labelled relevant results |
| Retrieval precision and recall | 100% each within this fixture set |
| Citations pointing to supporting statements | 11 of 13 (84.6%) |
| Verified claims | 3 of 8 (37.5%) |
| Incorrect promotions | 0 |

Citation accuracy scores the scripted drafts, including deliberate mistakes. A matching citation alone cannot establish independent corroboration. These regression fixtures do not estimate live model accuracy or search engine recall.

## Product checks

An isolated dashboard running offline provider fixtures showed an unchecked online control, the selected provider, a pending fetch, two goal-derived searches, two accepted URLs, a change from 0% to 100% verified coverage and one saved memory. The checkbox reset after launch. Aborting a second run during retrieval showed STOPPED and a cancelled page, with no report. At 929 px the web panel's scroll and client widths both measured 561 px.

A public NASA page returned HTTP 200, passed sanitization and yielded an 800-character passage. DuckDuckGo returned HTTP 202 without results. The live mission reported a failed search, kept the answer unverified and did not substitute mock results. No operator SearXNG endpoint was configured, so that adapter was exercised with HTTP fixtures.

An explicit [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) mission for Saturn rings completed two real searches and attempted four publisher pages. Three were rejected and one yielded usable evidence. The scripted answer remained unverified and created no verified memories. The live checks used scripted generation. No live Ollama or hardware performance measurement was attempted.

QA and product acceptance approved for PR submission and human review. The local-first default, single selected provider, best-effort internet access and conservative English claim verification are documented in the README.
