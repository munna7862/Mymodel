# Sprint 33 acceptance report

The [plan](../../planning/sprints/sprint_33_plan.md) and [catalogue](test_cases_catalog_sprint_33.md) cover explicit refresh, evidence protection, audit history, consent and delivery. Seven of the first eight tests failed against the merged baseline. SQLite already handled a forced insertion failure.

## Product and integration checks

| Scenario | Observed outcome |
| --- | --- |
| Chrome dashboard with temporary local data and scripted generation | A 50-day-old finding triggered a refresh warning for *Latest Atlas stations*. Preparing the mission preserved the question, selected refresh and left web access off. After launch the dashboard reported one correction from 12 to 15 stations and reset the control. |
| API mission with two newly ingested documents | A restarted application recalled only the new count. The old record retained its evidence. |
| Explicit online refresh with simulated search and pages | Cached hits did not enter the prompt. The second query looked for conflicting evidence. Two agreeing sources permitted a correction. A contrary third source preserved the old record. |
| Current independent rivals | Both stayed out of normal and time-sensitive answers, including after a source changed. A later verified revision resolved the dispute. |
| Replays, older evidence and simulated output | No duplicate version or downgrade. Concurrent replays produced one change. |
| Forced SQLite error | Previous record and outbox remained intact. |
| Access and privacy | Cross-origin clients could not launch, list, inspect or stop refresh work. Remote generation was refused. No refresh content was broadcast. |

## Review and regression

The independent technical and security reviewer approved the implementation through `b782c56`. Review fixes protected historical measurements and identifiers, isolated disputes from freshness filtering, extended local access checks and retained compatibility with early audit entries.

- `uv run --offline --locked python -m pytest -q tests/integration/test_knowledge_refresh.py` passed all 20 cases.
- `uv run --offline --locked python -m pytest -q -m "not hardware"` passed 798 tests on Windows. Eight hardware cases were excluded and six deprecation warnings remain.
- `node --test tests/ui/chat_console.test.mjs`, syntax checks on both changed JavaScript modules and Git whitespace checks passed.

These tests used generated fixtures and real temporary SQLite stores. No live web search, GPU benchmark or live Ollama evaluation was performed. Fetch dates cannot establish publication dates. Ambiguous relationships and unsupported paraphrases may require manual research.
