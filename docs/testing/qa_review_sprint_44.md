# Sprint 44 | Stale-lock doctor review

**A crash no longer leaves NOVA stuck behind a lock file that someone has to find and delete by hand.** Locks now say who holds them, and `nova doctor locks --fix` clears only the ones whose owner is gone.

[Plan](../../planning/sprints/sprint_44_plan.md) · [Tests](test_cases_catalog_sprint_44.md)

## Limits

Process liveness is checked with psutil on the same host. A lock is cleared only when its owner is confirmed gone; an owner that can't be inspected, a lock from another host, and a lock written by an older NOVA version (no owner record) are only reported. Clearing is serialized per lock by a `.doctor` guard file: since a stale lock's owner is gone, only a doctor can remove it, so the file inspected under the guard is the file removed. A doctor interrupted mid-clear leaves its guard behind, and later runs report `doctor_busy` until it is removed by hand.
