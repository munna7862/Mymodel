# Sprint 29 acceptance review

## Technical and security review

The independent reviewer requested changes on b220822. The review found detached malformed citations, incomplete handling of negation, a training export bypass, privacy and lineage gaps, and premature mission completion. The reviewer approved the corrections at dbc7086 after rechecking the failure cases. The follow-up layout change affects presentation only.

## Automation

The locked Windows environment passed 683 tests using `uv run --locked python -m pytest -m "not hardware"`. Eight hardware cases were excluded. Four existing pytest and Starlette deprecation warnings remain. The baseline had 628 passing cases. JavaScript module syntax and Git whitespace checks passed.

A second full run after the layout fix also passed 683 tests. It reported three additional SQLite worker warnings about a closed event loop during the live WebSocket tests. A focused rerun of the new research tests, dashboard flow and live WebSocket tests with `-W error::pytest.PytestUnhandledThreadExceptionWarning` passed all 64 cases. The intermittent warnings could not be reproduced in that run. Their root cause remains open.

The 12 labelled scoring cases in [test_research_verification.py](../../tests/unit/test_research_verification.py) produced all 15 expected statement verdicts and all 12 coverage values, including 1/2 and 1/3. Mean absolute error against these coverage labels was zero. This is a small deterministic regression set. It does not measure real-world factual accuracy or calibrate a probability of truth.

[Integration tests](../../tests/integration/test_research_verification_flow.py) ingest in-memory documents into SQLite, exercise the Ollama provider via an offline HTTP transport, check one bounded revision, verify CLI/API output and memory rows, and run the standalone export. Mock output and failed report writes produce no verified memories.

## Product review

A local dashboard mission with an isolated database displayed a supported statement, both source quotes, an invented reference flagged UNKNOWN, 50% coverage and one saved memory. Reopening the mission preserved those details. At a 929 px viewport the original grid overflowed. With the responsive stylesheet loaded the mission grid and content both measured 606 px wide. A transient live WebSocket frame error appeared during browser testing. A subsequent connection to the same endpoint opened successfully. Mission polling and the report worked throughout.

Approved for a separate pull request. Human merge remains required. No live model, hardware load test or web search was used. Offline checks are conservative English heuristics within the retrieved excerpts. See the README for source criteria and limitations.
