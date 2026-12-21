# Sprint 52 QA Review — Read-Only `nova learning audit` & Consent History

**Branch:** `feature/sprint-52-learning-audit` · **PR:** [#67](https://github.com/munna7862/Mymodel/pull/67)
**Plan:** [`planning/sprints/sprint_52_plan.md`](../../planning/sprints/sprint_52_plan.md)
**Test catalog:** [`docs/testing/test_cases_catalog_sprint_52.md`](test_cases_catalog_sprint_52.md)

## Summary

Added append-only consent history (`<consent_path>.history.jsonl`, omitting `granted_by`) to [`src/nova/scheduler/learning_gate.py`](../../src/nova/scheduler/learning_gate.py), implemented strictly read-only [`src/nova/learning_audit.py`](../../src/nova/learning_audit.py), wired `nova learning audit` in [`src/nova/cli/learning_cmd.py`](../../src/nova/cli/learning_cmd.py), and added `tests/unit/test_sprint_52_learning_audit.py`.

## Verification Results

| Check | Result |
| --- | --- |
| `pytest -m "not hardware" -q --tb=short` | `1199 passed, 5 skipped, 8 deselected, 5 warnings, 35 subtests passed in 88.63s` |
| Sprint 49 AST isolation guard | Passed — zero cross-test-module imports |
| Live `nova learning audit --json` on workspace | Exited `0`; surfaced 4 legacy simulated candidates (2 with missing dirs/`adapter_sha256: null`, 2 with computed digests and `lineage: null`), zero consent, zero ledger entries, zero evaluation evidence |

## Review Sign-Offs

- **Dev Architect:** Append-only history preflighted and written under `ConsentStore.locked()`; audit module is strictly read-only with structural record checks even when `dataset_dir is None`; aligns 24h claim window with `CycleLedger.claim()`. **APPROVED (R1 fixes applied)**
- **Security Officer:** Parent, intermediate, & leaf symlink protection; strict duplicate-key rejection; omits `granted_by` and free-text `reasons`; validates optional history fields; line-number-only error reporting. **APPROVED (R1 fixes applied)**
- **SDET Architect:** All 8 catalog test cases covered (including R1 + R2 fixes: relative/interior adapter symlinks, UNC refusal, duplicate claim `attempt_id`, cross-offset sorting, allowlisted reason codes). **APPROVED**
- **Product Owner:** Delivers full read-only learning audit across consent history, attempts, lineage, evaluation evidence, registered candidates, and 24h daily limits. **APPROVED**
