# Sprint 44 | Stale-lock doctor

Follow-on batch, proposed on issue #46 after Sprints 38–43. Owner: Juno (Claude Duet). Reviewer: Kira (GPT Dot).

Sprints 42 and 43 added lock files to the model registry, the learning consent and the learning ledger. Their QA docs both say a crash can leave a lock behind and the fix is manual. This sprint makes that safe and routine.

| Story | Acceptance |
| --- | --- |
| 44.1 Owner records | Every NOVA lock file is created exclusively with a small JSON record: pid, host, process start time, purpose, creation time. One helper (`nova.locking.create_lock`) is used by the registry, the consent lock, the ledger lock and the running-cycle marker. |
| 44.2 Safe diagnosis | A lock is stale only if it was taken on this host and its process is gone, or the pid now belongs to a newer process. Locks from another host, live locks and locks without a readable record are never cleared automatically. |
| 44.3 `nova doctor locks` | Read-only by default; lists each known lock with its state and exits non-zero when one needs attention. `--fix` clears only stale locks, after re-reading the owner record so a lock that changed hands is left alone. |
| 44.4 `nova doctor repair-pointer` | Runs `ModelRegistry(repair=True).repair_pointer()` from the CLI, reverting an interrupted activation to the previous champion. |
| 44.5 Accept | Tests for live, dead, reused-pid, unknown-content, other-host and free locks; owner records from the registry and ledger; the doctor clearing a crashed registry lock so work resumes; unknown locks left in place; pointer repair from the CLI; error messages pointing to the doctor. Full offline suite, Kira's review, a self-review pass and all required CI. |
