# Sprint 55 — Sprint 53 Baseline Hardening, Root-Cause Audit & RTX 3050 Runbook

**Branch:** `feature/sprint-55-train53-hardening-and-runbook`  
**Base commit:** `7b280e6` (`main`)

## Goal

Complete high-value CPU-only hardening and documentation before the manual RTX 3050 Sprint 53 GPU sweep resumes (currently paused for a power cut): prevent cross-quantization or malformed baseline comparisons, document the exact Sprint 40 12-row training-data root-cause audit, and fix stale laptop launch commands in the Sprint 53 runbook and master tracker.

## User Stories & Acceptance Criteria

### Story 55.1 — Fail-Fast Baseline & Quantization Validation
- `experiments/adapter/train53_cuda.py:_load_baseline_validation()` MUST verify:
  - `data.get("snapshot") == verified` (`baseline_snapshot_mismatch`),
  - `data.get("quantization") == "nf4_double_fp16"` (`baseline_quantization_mismatch`),
  - `overall` and `by_slice` are dicts, `overall.prompts` is an exact `int` equal to `EXPECTED_VALIDATION_PROMPTS` (`384`, rejecting `bool`), and `by_slice` contains exactly `SLICES` as dicts (`invalid_baseline_validation`).
- `experiments/adapter/train53.py:compare_candidates()` MUST reject reports with non-string `quantization` (`invalid_quantization`) or mixed/partially missing `quantization` values (`quantization_mismatch`).

### Story 55.2 — Sprint 40 12-Row Data Audit & Corrected RTX 3050 Runbook
- Record the exact composition of `generate_partition("train")[:12]` (`conflict: 4`, `prefix_distractor: 3`, `property_switch: 3`, `missing: 2`; `choices: N=6, A=3, B=3`; `10` unique families) alongside Codex's `qwen-nf4-comparison.json` / `qwen-nf4-adapter12-ood.json` `both_orders` and `choice_counts` findings.
- Record measured 384-row NF4 evaluation durations (`91.8s` baseline, `97.2s` adapter) and prompt character lengths (`235–240` train, `279–284` validation).
- Replace stale `uv run` instructions in `docs/testing/qa_review_sprint_53.md` with the verified PowerShell command using `experiments/adapter/.venv/Scripts/python.exe` and `PYTHONPATH` including the unpacked `bitsandbytes` wheel directory, plus post-selection held-out evaluation and replay commands.
- Update `task.md` Sprint 53 readiness section to reflect the offline-provisioned `experiments/adapter/.venv` and current blockers (AC power cut, available RAM `< 6,144 MiB`).

### Story 55.3 — Offline Test Coverage & Review Gates
- Add unit tests covering `_load_baseline_validation()` and `compare_candidates()` quantization checks in `tests/unit/test_sprint53_balanced_training.py`.
- Pass Sprint 53 and related adapter unit tests plus full non-hardware regression checks (`pytest -m "not hardware"`).
- Do not modify hardware safeguards, `train40_cuda.py`, `nf4.py`, or model files.
- Open a PR via `gh pr create` and complete 2 rounds of independent review.
