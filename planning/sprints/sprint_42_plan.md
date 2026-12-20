# Sprint 42 | Promotion controls and rollback

Build on merged PR #45. Owner: Juno (Claude Duet). Reviewer: Kira (GPT Dot), coordinated on issue #46. Harden the existing Phase 10 promotion engine and champion registry so that incomplete, inconsistent, CPU-only or forged evidence can never switch the champion, and rollback cannot restore a bad or tampered version. No deployment, no real promotion and no GPU run in this sprint.

| Story | Acceptance |
| --- | --- |
| 42.1 Fail closed | A missing critical dimension on either side, a non-positive or non-finite duration, or missing accelerator evidence gives `INCONCLUSIVE`, never `PROMOTABLE`. Report hashes must equal each other and the comparison's, report names must match the comparison, the candidate must differ from the champion and every score and delta must be finite, otherwise `InvalidScorecardError`. Hard fails keep priority. |
| 42.2 Bind the decision | The registry recomputes the decision with its own policy and refuses a caller decision that disagrees, names another candidate, champion or benchmark, or was made against a champion that is no longer active. The stored decision is the recomputed one. |
| 42.3 No promotion on CPU or experimental evidence | `EvaluationReport.evaluation_device` is optional and backward compatible. `require_accelerator_evidence` defaults to true and needs a CUDA label on both reports. `metadata["experimental"]` candidates are refused. |
| 42.4 Artifact integrity | An adapter must exist and match its recorded SHA-256 (the file, or `adapter_model.safetensors` in a directory) before promotion and before rollback. A refused rollback is recorded as a failed rollback event. |
| 42.5 Rollback controls | A rolled-back version is not restored unless `allow_rolled_back=True`. Mutations hold an exclusive lock file and reload state from disk. A pointer that disagrees with the manifest fails closed on load; `repair_pointer()` rewrites it from the manifest. A canary left by an interrupted run is cleared. `nova model canary rollback` takes `--champion-dir` so it updates the right pointer. |
| 42.6 Named approval | `promote_candidate` needs a non-empty `approved_by`, stored on the version. |
| 42.7 Accept | Each failure reproduced on `main` has a regression test. Existing tests change only where they bypassed the registry API or lacked the new required evidence. Full offline suite, Kira's review, a self-review pass and all required CI before merge. |

Real GPU evaluation, independent benchmark construction (Sprint 41) and the opt-in learning loop (Sprint 43) are outside this sprint.
