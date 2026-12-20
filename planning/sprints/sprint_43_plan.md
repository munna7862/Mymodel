# Sprint 43 | Opt-in learning loop

Builds on Sprint 42 (#48) and Sprint 41 (#49). Owner: Juno (Claude Duet). Reviewer: Kira (GPT Dot), coordinated on issue #46.

Before this sprint, `TrainingScheduler.run_cycle()` trained a candidate whenever the machine was idle and enough samples passed the quality gate. It never promoted, but nobody had to agree to it, nothing expired and nothing kept benchmark content out.

| Story | Acceptance |
| --- | --- |
| 43.1 Off unless opted in | `LearningConsent` (id, version, who, when, expiry of at most 7 days, allowed sources, synthetic yes/no, cycles per 24 hours) lives in `config/learning_consent.json`. Missing, malformed, expired, not-yet-active, revoked or over-long consent means `DISABLED` before the governor, the collector or the GPU are touched. A missing or unverifiable held-out benchmark also means `DISABLED`. |
| 43.2 Bound to one consent | Each cycle records the consent id and version. The consent is re-read before training, at every training step and after training before registration; revoked, expired or replaced consent stops the run and registers nothing. `resume_training` goes through the same gate. |
| 43.3 Daily cap counted first | A persistent ledger, under a lock, counts the attempt before training starts. The cap is a rolling 24 hours per consent, survives restarts and holds under concurrent claims. Only one cycle runs at a time across processes. Failed runs count. |
| 43.4 Data scope | Only consented source types; synthetic samples only when named. Samples naming any entity from the frozen held-out splits are dropped and counted. This is an exact-name guard, not a semantic guarantee, and the guard never passes held-out rows to training. |
| 43.5 Never promotes | The scheduler and gate don't import the model registry, the promotion engine or network modules (static test). |
| 43.6 Audit | Each cycle appends one outcome line: consent id and version, attempt id, state, counts, dropped reasons, lineage hashes (no sample text), candidate id, whether it was registered. Growth is bounded by the daily cap. |
| 43.7 CLI | `nova learning status` (read-only), `enable` (needs `--by`, `--sources`, at most 7 days, and a typed yes unless `--yes`), `disable`. |
| 43.8 Accept | Tests for each disabled reason, the expiry boundary, scope and guard drops, revocation between curation and training, replacement mid-training, revocation after the final step, cap across restarts, failed runs counting, the rolling window, concurrent claims, a second scheduler, gated resume, static isolation and the CLI. Existing scheduler tests get a consent fixture. Full offline suite, Kira's review, a self-review pass and all required CI before merge. |
