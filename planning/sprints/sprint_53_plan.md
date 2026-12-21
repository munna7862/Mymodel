# Sprint 53 — Balanced 3B QLoRA Training, Full-Validation Selection & Per-Slice Regression Prevention

## Context & Problem Statement

The guarded 12-step Sprint 40 QLoRA smoke trial on `Qwen/Qwen2.5-3B-Instruct` demonstrated that the RTX 3050 6 GB laptop can train, save, reload, and independently evaluate a 3B NF4 adapter offline (PRs #60, #61, #62). However, the 384-row held-out `test_ood` comparison exposed severe regression and bias:

- `missing`: `100.00% → 6.25%` (`−93.75 pp`)
- `conflict`: `100.00% → 98.44%` (`−1.56 pp`)
- `prefix_distractor`: `3.13% → 4.69%` (`+1.56 pp`)
- `property_switch`: `2.34% → 52.34%` (`+50.00 pp`)
- Overall: `35.16% → 36.46%` (`135/384 → 140/384`, `+5` net)
- Prediction bias shifted from `N`-collapse (`5 A / 7 B / 372 N`) to `A`-bias (`156 A / 25 B / 203 N`).

Root cause in `experiments/adapter/train40_cuda.py`: `train[:12]` contained only 2 `missing` rows (steps 5–6, zero in steps 7–12) with unpaired `batch=1` updates at `lr=5e-4`, and `validation[:12]` contained only 1 `missing` row (skewed `7 B / 3 A / 2 N`), masking the collapse.

## Goal

Build a separate, guarded 3B training, full-validation evaluation, and multi-candidate comparison runner (`experiments/adapter/train53.py` and `train53_cuda.py`) that trains with paired, slice-balanced family batches, prevents per-slice regression via explicit gates, logs learning curves, and selects candidates strictly on the full 384-row `validation` split without touching held-out `test_iid`/`test_ood` or activating any adapter.

`experiments/adapter/train40_cuda.py` remains untouched as the 12-step hardware smoke check. `experiments/adapter/nf4.py` remains untouched; saved adapters must satisfy `nf4._check_adapter` (`r=8`, `lora_alpha=16`, `target_modules=["q_proj", "v_proj"]`, `lora_dropout=0`).

## User Stories & Acceptance Criteria

### Story 53.1 — Paired, slice-balanced family batch schedule
- Support step budgets `24`, `48`, `96`, and `128` (multiples of 4 up to 1 full epoch = 128 families = 384 training rows).
- Group training rows by slice (`property_switch`, `prefix_distractor`, `conflict`, `missing`) and by family (`family_batches`).
- Shuffle families deterministically per slice using a caller-supplied seed, and emit cycles of 4 families (one from each slice) with shuffled slice order inside each cycle so the final step is not fixed to one slice.
- Enforce exact 1:1:1 `A:B:N` label balance, equal family counts per slice (`steps // 4`), and paired source orders in every family step.

### Story 53.2 — Full-validation evaluation & per-slice regression gates
- Evaluate strictly on all 384 rows of the `validation` split (exact ID set match).
- Report per-slice metrics (`evidence.score`), overall prompt accuracy, family-complete accuracy, both-orders consistency, minimum slice accuracy, `A`/`B`/`N` counts, `ab_skew = |A - B| / max(1, A + B)`, and `max_choice_share = max(A, B, N) / prompts`.
- Enforce configurable `RegressionPolicy` gates (default: `min_overall_gain=0.05`, `max_slice_drop=0.10`, `min_slice_accuracy=0.50`, `max_ab_skew=0.25`, `max_choice_share=0.55`, `min_both_orders=0.50`).
- Reject the 12-step failure profile (missing collapse, low `prefix_distractor`, `A`-bias) and single-label collapse; accept a strong balanced candidate.

### Story 53.3 — Guarded CUDA balanced QLoRA runner
- Reuse Sprint 40 snapshot verification (`verify_snapshot`), hardware guards (`_guard`: AC power, temp `< 78°C`, VRAM/RAM/disk), SQLite exclusive lock + staging (`exclusive_run`), NF4 double FP16 loading, and two-file machine-independent adapter packaging (`_artifact`).
- Use `GradScaler("cuda")` with finite gradient checking, overflow tracking, and refusal (`excessive_gradient_overflow`) if skipped steps exceed `max(2, steps // 4)`.
- Use linear warmup (`max(2, steps // 10)` steps from `0.1` to `1.0`) followed by cosine decay to `0.1` at the final step; default `lr=1e-4`, validated in `[1e-5, 5e-4]`.
- Accumulate cross-entropy loss across all rows of each family before stepping (`loss / len(family)`).
- Support optional `--baseline-validation` JSON reuse (checked against snapshot identity/digest) or score full 384-row validation with adapter disabled.
- Verify reload determinism on a stratified 32-row validation subset (8 rows per slice, sorted by `id`) via `_check_reload`.
- Never read `test_iid` or `test_ood`. Hardcode `promotion_allowed: False` and `heldout_used: False`.

### Story 53.4 — Automated learning curves & multi-candidate comparison
- Provide `plan`, `compare`, and `run` CLI subcommands under `python -m experiments.adapter.train53`.
- Record per-step learning curve entries (`step`, `slice`, `family`, `rows`, `loss`, `lr`, `grad_norm`, `skipped`, `temperature_c`, `free_vram_mib`) in `learning_curve.json`.
- Rank multiple candidate reports strictly on validation metrics (gate pass first, then `complete_groups`, `accuracy`, `min_slice_accuracy`, `-ab_skew`, `-steps`, label) and select `recommended_candidate: None` when no candidate passes the gate.
- Render machine-path-free Markdown summary reports (`summary.md` and `compare --out-md` with no-clobber protection) with tables and next-step commands for held-out `evaluate --nf4` on the validation winner only.

### Story 53.5 — Offline CPU test suite & QA verification boundary
- Full CPU-only unit test suite (`tests/unit/test_sprint53_balanced_training.py`) covering schedule balance, split isolation, LR schedule, regression gates, ranking, Markdown rendering, CLI refusals, and `nf4._check_adapter` compatibility.
- Document exact verification boundary in `docs/testing/qa_review_sprint_53.md` with copy-paste commands to run the 24/48/96-step RTX 3050 sweep offline.

## Non-Goals
- No modification to `experiments/adapter/train40_cuda.py` or `experiments/adapter/nf4.py`.
- No modification to the champion registry, `APPROVED_BASES`, or automatic promotion/activation.
- No held-out `test_iid` / `test_ood` evaluation during training or hyperparameter selection.
- No paid APIs, cloud GPUs, or new Python dependencies.
