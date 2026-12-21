# Sprint 52 — Read-Only `nova learning audit` & Append-Only Consent History

## Context & Problem Statement

NOVA's learning loop records attempts in `ledger.jsonl`, candidate adapters in `models/candidates/candidate_registry.json`, evaluation records in `models/registry/evaluations/*.json`, and consent in `config/learning_consent.json`. Previously:
1. `ConsentStore` overwrote `config/learning_consent.json` in place on every `grant()` / `revoke()`, leaving no persistent consent history for unused grants or revocations.
2. `CandidateAdapterRegistry._load_index()` silently returned `{}` on corrupt JSON, hiding corruption.
3. Operators had no single read-only command (`nova learning audit`) correlating consent history, training attempts/outcomes, candidate lineage, evaluation evidence, registered candidates, and rolling 24-hour daily limits.

*(Originally proposed as Sprint 51; renumbered to Sprint 52 because Sprint 51 was used for PR #58 recovery stabilization.)*

## User Stories & Acceptance Criteria

### Story 52.1 — Append-only consent history
- `ConsentStore` writes an append-only JSON-lines event log at `<consent_path>.history.jsonl` under its existing exclusive lock on every `grant()` and `revoke()`.
- Omit free-text `granted_by` from history events.
- Keep `read()`, `check()`, and existing `ConsentStore` behavior 100% backward-compatible.

### Story 52.2 — Strictly read-only `build_learning_audit()`
- Never create directories, mutate files, take locks, or instantiate `CandidateAdapterRegistry(...)` / `ModelRegistry(...)`.
- Enforce parent-directory and leaf symlink checks, strict JSON duplicate-key rejection, and no raw content echoing (line numbers only for malformed JSONL lines, truncated after 5).
- Report six sections plus structured `issues`:
  1. **Consent**: current state (without `granted_by`), append-only history events, and distinct `(consent_id, consent_version)` observed in `ledger.jsonl`.
  2. **Activity & Daily Limits**: claims in rolling 24h window (current consent & total), `max_cycles_per_day`, `remaining_cycles_24h`, and total claim/training_start/outcome counts.
  3. **Attempts & Outcomes**: correlated per-`attempt_id` records (`claim` + `training_start` + `outcome`) plus unlinked outcomes.
  4. **Registered Candidates & Lineage**: read strictly from `candidate_registry.json` (flagging corruption), enriched with read-only `adapter_sha256` (when safe inside `candidates_dir`) and linked `training_start` lineage.
  5. **Evaluation Evidence & Registry Summary**: verified records from `registry_dir/evaluations/*.json` (digest, 24-hex `run_id`, `base_profile`, optional `--dataset-dir` verification), linked to candidates by `adapter_sha256`, plus active version/count/rollback summary.
  6. **Issues**: any symlink, unreadable/corrupt file, malformed line, or invalid record.

### Story 52.3 — `nova learning audit` CLI
- Options: `--consent-path`, `--ledger-path`, `--candidates-dir`, `--registry-dir`, `--dataset-dir`, `--json`.
- Exit code `1` when `report["issues"]` is non-empty, else `0`.

### Story 52.4 — Isolated offline unit & CLI tests
- Add `tests/unit/test_sprint_52_learning_audit.py` importing strictly from `tests.helpers.*` (zero cross-test-module imports).
