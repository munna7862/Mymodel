# Sprint 50 — Read-Only `nova doctor check`

## Context & Problem Statement

Safety checks from Sprints 41–46 and PR #58 exist across locks, the champion registry, imported evaluation records, the learning ledger, and consent. Operators need one strictly read-only command (`nova doctor check`) to inspect NOVA's complete state and exit non-zero when anything needs attention, without creating directories, repairing files, or echoing sensitive file contents.

This sprint finalizes the original Sprint 50 draft (`89f1507`) with three fixes identified during review:
1. Detect orphan `active_champion.json` pointers when `registry_manifest.json` is missing or empty (aligned with PR #58 safe recovery).
2. Validate `registry_manifest.json` and `active_champion.json` directly instead of instantiating `ModelRegistry(...)` (which calls `mkdir` and fails on valid empty manifests).
3. Validate required fields and timezone-aware ISO `at_utc` timestamps on learning ledger entries (`claim`, `training_start`, `outcome`).

## User Stories & Acceptance Criteria

| Area | `ok` / `info` | `problem` |
| --- | --- | --- |
| Locks (checked first) | none held (`ok`); live lock (`info`) | stale, unknown owner, other host, unverifiable, doctor busy, in use, or leftover `.doctor` guard |
| Registry | matching active champion (`ok`); no registry and no pointer (`info`); valid empty manifest and no pointer (`info`) | symlinked manifest/pointer, orphan pointer with missing or empty manifest, interrupted `pending_activation`, missing champion folder, corrupt manifest/pointer, pointer/manifest mismatch |
| Run records | intact self-digest, `run_id`, approved base profile, and optional `--dataset-dir` score re-verification (`ok`); none (`info`) | symlinked dir/file, leftover `.staging` file, unexpected entry, tampered/non-canonical record, withdrawn profile, failed split verification |
| Ledger | all entries valid (`ok`); no ledger yet (`info`) | symlink/non-file, unreadable UTF-8/JSON, unknown type, missing required fields, or naive/invalid `at_utc` (counted, line numbers only) |
| Consent | active until expiry, or off due to missing/expired/revoked (`info`) | symlink or unreadable/malformed consent file |

Messages name only the check and path/line numbers, never record, consent, or ledger contents. Exit code is `1` when any finding has `level == "problem"`, else `0`.
