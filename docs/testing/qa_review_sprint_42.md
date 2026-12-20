# Sprint 42 | Promotion controls review

**No promotion path accepts incomplete, CPU-only or forged evidence any more.** These six cases were reproduced on `main` at `89f1cce` before any change, and each now has a regression test:

| Case on `main` | Before | After |
| --- | --- | --- |
| Candidate report missing `factuality` | PROMOTABLE | INCONCLUSIVE |
| Champion duration 0 ms, candidate 10⁹ ms | PROMOTABLE | INCONCLUSIVE |
| Candidate duration NaN | PROMOTABLE | INCONCLUSIVE |
| Candidate report hash differs from champion's | PROMOTABLE | InvalidScorecardError |
| Forged decision, 5 hard fails, adapter path missing | promoted to v2 | refused, v1 stays active |
| Rollback to a version rolled back earlier | restored as ACTIVE | refused unless `allow_rolled_back=True` |

Found while testing: `nova model canary rollback` built the registry with the default champion directory whatever `--registry-dir` said, so it could update a different pointer from the registry it changed. It now takes `--champion-dir`.

[Plan](../../planning/sprints/sprint_42_plan.md) · [Tests](test_cases_catalog_sprint_42.md)

## Test changes to existing files

Four tests wrote the manifest directly without the pointer; they now write the pointer too, because a missing pointer is treated as corruption. The promotion and integration helpers now label reports with a CUDA device and include all three critical dimensions, because missing evidence no longer passes. The integration promotion uses a real adapter file with its SHA-256 and a named approver.

## Limits

The accelerator check trusts the device label written into the report. Sprint 41's independent evaluator should record it from the runtime rather than from configuration. The lock is a plain lock file: a crash can leave it behind, and the error names the file to remove after checking no NOVA process is running.
