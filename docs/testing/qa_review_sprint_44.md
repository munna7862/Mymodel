# Sprint 44 | Stale-lock doctor review

**A crash no longer leaves NOVA stuck behind a lock file that someone has to find and delete by hand.** Locks now say who holds them, and `nova doctor locks --fix` clears only the ones whose owner is gone.

[Plan](../../planning/sprints/sprint_44_plan.md) · [Tests](test_cases_catalog_sprint_44.md)

## Limits

Process liveness is checked with psutil on the same host. A lock written by an older NOVA version has no owner record and is only reported. Clearing re-reads the record before removing the file, which narrows but can't fully close the window in which another process takes over the same lock path; the next mutation still takes the lock exclusively, so the worst case is a refused operation, not two writers.
