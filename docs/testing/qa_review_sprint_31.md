# Sprint 31 acceptance report

## Review and regression

The first six cases failed before implementation. The CLI included an old transcript and unrelated Jupiter material when asked about Saturn. The new checks exercise real SQLite writes, a reopened store, a real mission write path and mock generation. The [test catalogue](test_cases_catalog_sprint_31.md) maps these checks to the [sprint plan](../../planning/sprints/sprint_31_plan.md).

The independent technical and security reviewer approved the implementation through `656dcfc` after corrections to topic changes, time-sensitive follow-ups, malformed dates, cancellation and control characters. The reviewer separately checked 14 control characters in claims and URLs. All 28 unsafe variants stayed out of the prompt and display. The clean control remained available.

| Check | Result |
| --- | --- |
| `uv run --offline --locked python -m pytest -q tests/integration/test_verified_recall.py` | 30 passed |
| `uv run --offline --locked python -m pytest -q -m "not hardware"` | 764 passed on Windows, up from 734. Eight hardware tests excluded. Five deprecation warnings remain. |
| JavaScript module syntax and Git whitespace | Passed |
| CLI and API | CLI displayed sources and honored opt-out. JSON, SSE and WebSocket tests covered local access, opt-out and cross-origin requests. |
| Evidence checks | Expired, conflicting, changed and malformed evidence was withheld. A current replacement became available on the next turn. |
| Failure handling | A missing store stayed absent. A broken store allowed chat to continue without recall. |

## Dashboard and product check

An isolated local server used a temporary database and mock model. At a 929 px viewport, Agent Chat showed a fresh Saturn finding with both source dates and URLs, flagged a 370-day-old Neptune finding for refresh, and omitted recall when unchecked. Cancelling a pending HTTP request left the aborted message intact through the next turn. The chat panel had no horizontal overflow.

The browser opened a WebSocket and sent a chat frame but received no frames before the ten-second watchdog fired. HTTP fallback delivered the answer and research details. A separate live WebSocket client using the same local origin received four correlated tokens and the final matched recall report. Browser streaming remains unconfirmed in this environment.

QA accepts the local recall behavior with that transport limitation recorded. These tests verify which claims reach the model and the user. They do not measure live Ollama answer quality or GPU performance. No web lookup, training, paid service or model download was needed.
