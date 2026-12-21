# Sprint 48 — Replay Approved Base Profiles & Guarded NF4 Records

## Context & Problem Statement

Sprint 45 (`experiments/adapter/replay.py`) only replays legacy Sprint 41-form `smollm2-135m` records. Since then, Sprint 46 added approved base profiles (`qwen2.5-3b` pinned in PR #61) and PR #62 added guarded NF4 double-FP16 evaluation (`experiments/adapter/nf4.py`). Operators need one read-only replay CLI that handles legacy 135M records, non-NF4 approved base profiles, and `qwen2.5-3b` NF4 records without modifying any files or weakening verification.

## User Stories & Acceptance Criteria

### Story 48.1 — Base profile lookup via shared verifier
- `replay` resolves the base profile via `nova.evaluation.run_record.base_profile`; unknown or withdrawn profiles are refused there.
- The harness's `APPROVED_BASES[profile]` entry must equal the verifier's entry, and the record's `base` must match `harness.profile_base(profile)` canonically.

### Story 48.2 — Explicit local snapshot verification
- Non-legacy approved base profiles require `--snapshot DIR`; legacy 135M records refuse `--snapshot`.
- `validate_snapshot` verifies exact regular files and SHA-256 digests before model loading and again after scoring.

### Story 48.3 — Same comparison & JSON contract
- Scoring uses `evaluate(..., profile=...)` with the same token-boundary checks, earliest-choice tie rule, adapter binding, and mismatch report.
- Output JSON includes `"base_profile"` and `"quantization"`.

### Story 48.4 — Strict NF4 replay matching (PR #62 integration)
- Add `--nf4` flag to `experiments.adapter.replay`.
- NF4 records (`runtime.quantization == "nf4_double_fp16"`) require `--nf4`; non-NF4 and legacy 135M records refuse `--nf4`.
- NF4 replay loads lazily via `experiments.adapter.nf4.load` (never falls back to unquantized `torch_scorer`), runs the final `guard()` before reporting, and maps `nf4.Refused` cleanly to exit code `2` (`"NF4 replay refused: ..."`).
- Replay stays completely read-only (creates no files or locks).

### Story 48.5 — Isolated offline unit tests
- Update Sprint 45's profile refusal expectation to match the shared verifier message.
- Add `tests/unit/test_sprint_48_profile_replay.py` importing helpers solely from `tests.helpers.evaluation`.

## Non-Goals
- No changes to `experiments/adapter/nf4.py`, `experiments/adapter/evaluate.py`, or `src/nova/evaluation/run_record.py`.
- No registry writes, record publication, or adapter activation.
