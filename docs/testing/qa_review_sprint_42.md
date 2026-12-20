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

## Kira's plan review (issue #46)

1. `approved_by` and the CUDA label are audit metadata, not proof. They are documented as such; the actual control is that nothing in `src/nova` calls `promote_candidate`, so only an explicit operator call can promote. The decision is now bound to the evaluated artifact (`model_artifact_sha256` on both reports) and the evaluation run (comparison and report IDs stored on the version).
2. Directory adapters are hashed as a whole (each file's relative path and SHA-256), so `adapter_config.json` is covered. Config changes after evaluation or before rollback are refused.
3. All checks run under the mutation lock. Pointer switches are journaled, and fault injection at every write shows the previous champion stays the one active model. Writing these tests found a real bug in the first journal version (the revert read a cleared journal); it is fixed and covered.

## Limits

Kira's code review of `4459362` raised the same three points; the head after it also requires `evidence_source == "controlled_evaluation"` on both reports (synthetic, manual and unspecified reports are INCONCLUSIVE, and a regression shows a CUDA label plus an approver on hand-built reports cannot activate a candidate), and re-verifies the adapter immediately before the activation write.

Kira's second review (`61d15f4`): because `evidence_source` is still caller-supplied, **real activation is now disabled by default.** A default `ModelRegistry` refuses every report through its evidence verifier, so a well-formed report with the controlled label, a CUDA label, the right digest and an approver still cannot activate a candidate (regression test). Only explicitly isolated test registries pass a permissive verifier to exercise the transaction with synthetic reports. Sprint 41 will replace the default with verification against imported run records.

The fault-injection tests raise inside the process, so the lock is released by `finally`. A real killed process can leave `.registry.lock` behind; the recovery step is manual: confirm no NOVA process is running, delete the lock file, then open with `repair=True` and run `repair_pointer()` if the journal is pending.

`evidence_source`, like the device label, is still a field the caller fills in. Sprint 41 (independent evaluation) will make the evaluator the only writer of a run record that the registry cross-checks, so a hand-built report can't claim to be controlled. Until then, these fields separate synthetic and manual data from evaluation output by convention, not by proof.

The accelerator check trusts the device label written into the report. Sprint 41's independent evaluator should record it from the runtime rather than from configuration. The lock is a plain lock file: a crash can leave it behind, and the error names the file to remove after checking no NOVA process is running.
