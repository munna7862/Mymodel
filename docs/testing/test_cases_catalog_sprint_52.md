# Sprint 52 Test Cases Catalog — Read-Only `nova learning audit`

| ID | Story | Test Case | Expected Result |
| --- | --- | --- | --- |
| TC-52-01 | 52.2–52.3 | Empty workspace | Exit `0`, creates zero files/dirs, zero issues, `enabled: False`, zero claims/candidates/evaluations. |
| TC-52-02 | 52.1 | Consent grant → revoke → re-grant history | Append-only `<consent_path>.history.jsonl` records all 3 events in order without `granted_by`; `audit` exposes history and `ledger_consents`. |
| TC-52-03 | 52.2 | Full populated learning workspace with `--dataset-dir` | Correlates attempts, candidate lineage, evaluation `linked_candidates` by `adapter_sha256`, 24h daily limit accounting, and registry summary; workspace byte-identical afterwards. |
| TC-52-04 | 52.2 | Corrupt `candidate_registry.json` | Flagged in `issues` (exit `1`), NOT silently treated as empty `{}`. |
| TC-52-05 | 52.2 | Corrupt ledger, consent history, consent, manifest, and tampered record | All reported in `issues` (exit `1`) with line numbers only and zero raw payload echo. |
| TC-52-06 | 52.2 | Symlinked parent directories / leaves | Flagged in `issues` (exit `1`) without traversing symlink targets. |
| TC-52-07 | 52.3 | `--json` and human-readable output + exit codes | Valid JSON schema (`nova.learning_audit/1`); formatted output contains all sections; exit `0` when clean, `1` when issues exist. |
| TC-52-08 | 52.4 | Full non-hardware suite including Sprint 49 AST isolation guard | Zero failures, zero cross-test-module imports. |
