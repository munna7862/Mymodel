# Sprint 53 QA Review — Balanced 3B QLoRA Training & Regression Prevention

**Branch:** `feature/sprint-53-balanced-3b-training`
**Plan:** [`planning/sprints/sprint_53_plan.md`](../../planning/sprints/sprint_53_plan.md)
**Test catalog:** [`docs/testing/test_cases_catalog_sprint_53.md`](test_cases_catalog_sprint_53.md)

## Summary

Sprint 53 adds [`experiments/adapter/train53.py`](../../experiments/adapter/train53.py) (pure-Python scheduler, full-validation evaluator, regression gates, ranking, Markdown reporting, CLI) and [`experiments/adapter/train53_cuda.py`](../../experiments/adapter/train53_cuda.py) (opt-in guarded CUDA runner reusing Sprint 40 snapshot/hardware guards and NF4 double FP16 training). `train40_cuda.py` and `nf4.py` are untouched.

## Offline Verification Results

| Check | Result |
| --- | --- |
| `pytest tests/unit/test_sprint53_balanced_training.py tests/unit/test_sprint40_preflight.py tests/unit/test_nf4_evaluation.py tests/unit/test_sprint38_evidence.py tests/unit/test_sprint39_training.py tests/unit/test_sprint_46_base_profiles.py -q --tb=short` | `95 passed, 2 skipped, 35 subtests passed in 8.74s` (Windows skipped 2 symlink tests) |
| `python -m experiments.adapter.train53 plan --steps 48 --lr 1e-4` | Exit `0`; `all_families_paired: true`, `choice_counts: {"A": 48, "B": 48, "N": 48}`, `slice_steps: {"conflict": 12, "missing": 12, "prefix_distractor": 12, "property_switch": 12}`, `lr_start: 1e-05`, `lr_peak: 0.0001`, `lr_end: 1e-05`, `heldout_used: false`, `promotion_allowed: false`, `schedule_sha256: 90b9c00e56691dd1f213f84c85eaa83abcbe48b4e2ec1954171d3488e23ab245` |
| Adapter compatibility with `nf4._check_adapter` | Verified offline against `evaluate.APPROVED_BASES["qwen2.5-3b"]` |

## Verification Boundary

- Automated tests run strictly on CPU with no CUDA imports or live model weights.
- Live RTX 3050 CUDA execution of the 24-, 48-, and 96-step balanced runs is **pending manual execution on the laptop**.
- No held-out `test_iid` or `test_ood` rows are read by `train53`.
- No candidate is promoted, registered, or activated (`promotion_allowed: false`).

## Running the Guarded 24 / 48 / 96-Step Sweep on the RTX 3050 Laptop

Ensure AC power is connected, GPU temperature is below `78°C`, free VRAM is at least `3,600 MiB`, and free RAM is at least `6,144 MiB`. Replace `MODEL_DIR`, `MANIFEST.json`, and `RUNS_DIR` with local paths outside the snapshot.

```powershell
# 1. Inspect the 48-step balanced schedule (no GPU, no writes)
uv run --offline --locked --project experiments/adapter python -m experiments.adapter.train53 plan --steps 48 --lr 1e-4

# 2. Run 24 steps (scores and stores the 384-row baseline validation once)
uv run --offline --locked --project experiments/adapter python -m experiments.adapter.train53 run `
  --snapshot MODEL_DIR --manifest MANIFEST.json `
  --model-id Qwen/Qwen2.5-3B-Instruct --revision aa8e72537993ba99e69dfaafa59ed015b17504d1 `
  --output RUNS_DIR/s53-24-1e4 --steps 24 --lr 1e-4

# 3. Run 48 and 96 steps, reusing the 384-row baseline validation
uv run --offline --locked --project experiments/adapter python -m experiments.adapter.train53 run `
  --snapshot MODEL_DIR --manifest MANIFEST.json `
  --model-id Qwen/Qwen2.5-3B-Instruct --revision aa8e72537993ba99e69dfaafa59ed015b17504d1 `
  --output RUNS_DIR/s53-48-1e4 --steps 48 --lr 1e-4 `
  --baseline-validation RUNS_DIR/s53-24-1e4/report.json

uv run --offline --locked --project experiments/adapter python -m experiments.adapter.train53 run `
  --snapshot MODEL_DIR --manifest MANIFEST.json `
  --model-id Qwen/Qwen2.5-3B-Instruct --revision aa8e72537993ba99e69dfaafa59ed015b17504d1 `
  --output RUNS_DIR/s53-96-1e4 --steps 96 --lr 1e-4 `
  --baseline-validation RUNS_DIR/s53-24-1e4/report.json

# 4. Compare candidates strictly on validation and write a Markdown summary
uv run --offline --locked --project experiments/adapter python -m experiments.adapter.train53 compare `
  --reports RUNS_DIR/s53-24-1e4/report.json RUNS_DIR/s53-48-1e4/report.json RUNS_DIR/s53-96-1e4/report.json `
  --out-md RUNS_DIR/s53-comparison.md
```

Only if `compare` outputs a non-null `recommended_candidate`, evaluate **that single winner** on the frozen held-out splits with `experiments.adapter.evaluate --base-profile qwen2.5-3b --nf4 --split test_ood` (and `test_iid`), keeping it inactive pending review.

## Review Sign-Offs

- **Dev Architect:** Clean separation between pure-Python `train53.py` and CUDA `train53_cuda.py`; reuses Sprint 40 guards and `nf4`-compatible `LORA_CONFIG`; `train40_cuda.py` and `nf4.py` untouched. **APPROVED**
- **Security Officer:** No network/cloud calls, no new dependencies, strict snapshot and output containment checks reused, no machine paths in `summary.md`, `heldout_used: false`, `promotion_allowed: false`, exclusive no-clobber writes. **APPROVED**
- **SDET Architect:** All 13 catalog test cases covered; `95 passed, 2 skipped, 35 subtests passed` across Sprint 53 and related suites; `plan` CLI verified. **APPROVED**
- **Product Owner:** Directly addresses the 12-step `missing` regression (−93.75 pp) and `A`-selection bias with balanced schedules, full 384-row validation selection, regression gates, and automated learning curves. **APPROVED**
