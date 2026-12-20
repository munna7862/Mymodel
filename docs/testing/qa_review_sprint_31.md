# Sprint 31 acceptance report

## Review and regression

The first six cases failed before implementation. The CLI included an old transcript and unrelated Jupiter material when asked about Saturn. The new checks exercise real SQLite writes, a reopened store, a real mission write path and mock generation. The [test catalogue](test_cases_catalog_sprint_31.md) maps these checks to the [sprint plan](../../planning/sprints/sprint_31_plan.md).

The independent technical and security reviewer approved the implementation through `f03dc8e` after corrections to topic changes, time-sensitive follow-ups, malformed dates, cancellation and control characters. The reviewer separately checked 14 control characters in claims and URLs. All 28 unsafe variants stayed out of the prompt and display. The clean control remained available.

| Check | Result |
| --- | --- |
| `uv run --offline --locked python -m pytest -q tests/integration/test_verified_recall.py` | 30 passed |
| `uv run --offline --locked python -m pytest -q -m "not hardware"` | 764 passed on Windows, up from 734. Eight hardware tests excluded. Five deprecation warnings remain. |
| `node --test tests/ui/chat_console.test.mjs` | Passed on Node 24. Covers a silent open socket, connection confirmation, disconnect and recovery. |
| JavaScript module syntax and Git whitespace | Passed |
| CLI and API | CLI displayed sources and honored opt-out. JSON, SSE and WebSocket tests covered local access, opt-out and cross-origin requests. |
| Evidence checks | Expired, conflicting, changed and malformed evidence was withheld. A current replacement became available on the next turn. |
| Failure handling | A missing store stayed absent. A broken store allowed chat to continue without recall. |

## Dashboard and product check

An isolated local server used a temporary database and mock model. At a 929 px viewport, Agent Chat showed a fresh Saturn finding with both source dates and URLs, flagged a 370-day-old Neptune finding for refresh, and omitted recall when unchecked. Cancelling a pending HTTP request left the aborted message intact through the next turn. The chat panel had no horizontal overflow.

The browser opened a WebSocket but initially received no frames before the ten-second watchdog fired. Disabling compression worked once and failed on repeat, so the server defaults are unchanged. The dashboard now sends chat over HTTP immediately until NOVA confirms the socket with a connection message or heartbeat reply. On retest, local Chrome showed the answer and both sources in 1.6 seconds with a silent socket and 1.5 seconds of mock latency.

A separate live WebSocket client using the same local origin received four correlated tokens and the final matched recall report. The independent reviewer also checked reconnection during an HTTP request, opt-out, late frames and the next streamed turn. Browser WebSocket delivery was intermittent on this machine. The fallback returns the completed answer without token streaming.

QA accepts the local recall behavior with that transport limitation recorded. These tests verify which claims reach the model and the user. They do not measure live Ollama answer quality or GPU performance. No web lookup, training, paid service or model download was needed.
