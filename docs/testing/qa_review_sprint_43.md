# Sprint 43 | Opt-in learning loop review

**The learning loop now runs only while someone has said yes, for at most 7 days, within a daily cap, and it stops the moment that yes is withdrawn.** It still never promotes, and it now keeps named held-out benchmark entities out of training.

[Plan](../../planning/sprints/sprint_43_plan.md) · [Tests](test_cases_catalog_sprint_43.md) · [Coordination](https://github.com/munna7862/Mymodel/issues/46)

## Kira's plan review

- **Cap before training, under a persistent lock:** the claim is written to the ledger under a lock before the trainer is built; restart and concurrency tests cover it, and a running-cycle marker keeps a second scheduler out.
- **Bound to consent id and version:** every boundary compares id and version, so a new grant counts as a change, not a continuation. Re-read after training and before registration.
- **Offline and bounded:** the gate reads only the consent file, the ledger and the exported benchmark. Ledger and candidate growth are bounded by the daily cap. Held-out rows are read only to build the name guard; they never reach the trainer.
- **Exact-match leak guard is not semantic:** stated in the module and here.
- **Status read-only, no promote, publish or broader access:** tested.

## Kira's code review of `ce74d36`

1. **Resume is bound to the grant and inputs that produced the checkpoint.** When training starts, the ledger records the candidate, consent id and version and the input lineage hashes. A resume needs that record and the same consent id and version; otherwise it is refused (a pause under a broad grant followed by a revoke and a narrower grant can't resume). Resumed rows must be inputs of the paused run; others are dropped and counted. A checkpoint with no record is refused.
2. **No gap between the final check and registration.** Grants, revocations and the scheduler's final consent check plus `register_candidate` share a short consent lock, so a revocation lands before both or after both (tested by revoking from another thread during registration). Consent writes use unique staging files; twelve concurrent grants and revocations leave one valid file and no staging or lock files.
3. **Cleanup:** the running marker is cleared in a nested `finally`, even if writing the outcome fails.

Kira's re-review of `0f52cb6`: the lineage id alone didn't prove a resumed row was the same row. `training_start` now also records a SHA-256 per validated row over exactly what the model sees plus source and lineage (`prompt`, `completion`, `source_type`, `lineage_hash`; digests only, no text). A resume recomputes the digest for each incoming row and drops any that changed, even with the same lineage id (regression test); a record without row digests is refused. Resume rows must be the validated rows as trained, so text the quality gate scrubbed must be passed in its scrubbed form.

Revocation stops training at the next step boundary, not instantly; a step that is running finishes first.

## Behaviour changes for existing callers

- Default scheduler config has no held-out benchmark, so learning is off until an operator exports the Sprint 38 benchmark, sets `heldout_dataset_dir` and gives consent. That is deliberate.
- `resume_training` now drops dataset rows without a consented `source_type`.
- `samples_curated` counts samples after the consent and held-out filters, for new and resumed runs alike; dropped ones are in `dropped_samples`.
- A resumed run claims its own slot, so a pause and a resume use two of the day's cycles. Resumed datasets carry no synthetic flag, so the synthetic check applies only to new cycles.

## Limits

A crashed process can leave `ledger.jsonl.running` or `ledger.jsonl.lock` behind; the error names the file to remove after checking no NOVA process is running. Consent is a local file, so anyone who can write it can grant consent; this protects against accidental and unattended learning, not a hostile local user.
