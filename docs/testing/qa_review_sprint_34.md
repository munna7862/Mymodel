# Sprint 34 acceptance report

The [plan](../../planning/sprints/sprint_34_plan.md) and [test catalogue](test_cases_catalog_sprint_34.md) cover queue selection, autonomous execution, reporting and operational limits. The initial test collection failed on the merged baseline because the maintenance module did not exist.

## Product checks

| Check | Observation |
| --- | --- |
| Preview and empty queue | In an isolated working directory, CLI preview created no data directory. Status was initially empty. A single cycle recorded zero attempts and an idle state. |
| Prioritization | Fresh disagreements across different goals and equivalent wording were detected. Two records sharing a goal retained both IDs and the higher importance. Unsafe, simulated and tampered records were excluded. |
| Scheduled correction | Two newly ingested documents supported a change from 12 to 15 stations. After restart, recall returned only the new count, the prior version remained in history and the queue was empty. A separate test protected an unselected topic. |
| Periodic behavior and limits | A controlled timer verified the wait and next scan. Separate workers respected the SQLite lock, per-cycle cap, cooldown and rolling daily limit. A simulated abandoned attempt was marked interrupted on recovery. |
| Resource protection | Power loss deferred work and restored power allowed it. Simulated thermal pressure interrupted generation. Timeout and cancellation preserved the attempt charge. |
| Privacy | The CLI transport test saw only loopback model requests. Remote and cloud-tagged models were rejected. Local reporting excluded the question. Cross-origin and remote API requests were refused. |
| Browser | Isolated headless Chrome displayed a completed cycle, one due topic, one attempt and one correction. Expanding the recent attempts and updating the report worked without horizontal overflow at a 439 px panel width. |

## Review and regression

Independent technical and security review approved the implementation and subsequent test changes through `f648747`. The [tracker](../../task.md) records the fixes. The reviewer separately confirmed priority aggregation, alias-aware conflict checks, local-only reporting and budget recovery.

- All 16 scheduler integration cases passed with the locked environment.
- `uv run --offline --locked python -m pytest -q -m "not hardware" -W error::pytest.PytestUnhandledThreadExceptionWarning` passed 814 tests on Windows. Eight hardware tests were excluded and six deprecation warnings remain.
- The Node chat test, mission control JavaScript syntax and Git whitespace checks passed.
- An early full run reported intermittent SQLite thread warnings during a WebSocket test. The graph fixtures now close their stores before event loop shutdown. The strict regression command treats unhandled thread exceptions as errors.

The tests used real local SQLite files, scripted inference and controlled hardware readings. No worker was installed, left running or connected to a live model. The periodic timing check used a simulated wait. Long-running behavior on a physical idle laptop remains unmeasured.
