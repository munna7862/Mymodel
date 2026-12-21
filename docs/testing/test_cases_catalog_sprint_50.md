# Sprint 50 Test Cases Catalog — Read-Only `nova doctor check`

| ID | Test Case | Expected Result |
| --- | --- | --- |
| TC-50-01 | Empty workspace (no registry, pointer, records, ledger, or consent) | Exit `0`, creates zero files or directories, reports `info` for registry/ledger/consent and `ok` for locks. |
| TC-50-02 | Healthy workspace with `--dataset-dir` | Exit `0`, workspace byte-identical afterwards, reports active champion `ok`, scores re-verified, and learning on. |
| TC-50-03 | Valid empty registry manifest (no active champion, no pointer) | Exit `0`, reports `info` (never crashes on `get_active_champion`). |
| TC-50-04 | Orphan `active_champion.json` with missing or empty registry manifest | Exit `1`, `problem` in `registry` area. |
| TC-50-05 | Interrupted activation (`pending_activation` set), missing champion folder, pointer/manifest mismatch, or corrupt manifest | Exit `1`, `problem` in `registry` area. |
| TC-50-06 | Tampered run record, `.staging` leftover, and unexpected file in `evaluations/` | Exit `1`, `problem` in `records` area for each. |
| TC-50-07 | Withdrawn base profile on stored run record | Exit `1`, `problem` in `records` area naming approval issue. |
| TC-50-08 | Stale running marker, leftover `.doctor` guard, and live lock | Live lock is `info`; stale marker and guard are `problem`; nothing deleted. |
| TC-50-09 | Bad ledger lines (invalid JSON, unknown type, `claim` missing `at_utc`/`consent_id`, `training_start` missing fields, naive timestamp, `bool` `consent_version`) | Exit `1`, `problem` listing count and line numbers only, never payload contents. |
| TC-50-10 | Malformed consent vs revoked/expired consent | Malformed is `problem` (exit `1`); revoked/expired is `info` (exit `0`). |
| TC-50-11 | `--json` output schema and exit code | Valid JSON list of `{"area", "level", "detail"}`; exit `1` on problems, `0` otherwise. |
| TC-50-12 | Full non-hardware suite including Sprint 49 AST isolation guard | Zero failures, zero cross-test-module imports. |
