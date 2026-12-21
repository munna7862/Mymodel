# Sprint 53 QA Review — Balanced 3B QLoRA Training & Regression Prevention

**Branch:** `feature/sprint-53-balanced-3b-training`
**Plan:** [`planning/sprints/sprint_53_plan.md`](../../planning/sprints/sprint_53_plan.md)
**Test catalog:** [`docs/testing/test_cases_catalog_sprint_53.md`](test_cases_catalog_sprint_53.md)

## Summary

Sprint 53 adds [`experiments/adapter/train53.py`](../../experiments/adapter/train53.py) (pure-Python scheduler, full-validation evaluator, regression gates, ranking, Markdown reporting, CLI) and [`experiments/adapter/train53_cuda.py`](../../experiments/adapter/train53_cuda.py) (opt-in guarded CUDA runner reusing Sprint 40 snapshot/hardware guards and NF4 double FP16 training). `train40_cuda.py` and `nf4.py` are untouched.

## Offline Verification Results

| Check | Result |
| --- | --- |
| `pytest tests/unit/test_sprint53_balanced_training.py tests/unit/test_sprint40_preflight.py tests/unit/test_nf4_evaluation.py tests/unit/test_sprint38_evidence.py tests/unit/test_sprint39_training.py tests/unit/test_sprint_46_base_profiles.py -q --tb=short` | `95 passed, 2 skipped, 35 subtests passed in 8.74s` *(Sprint 53 baseline; Windows skipped 2 symlink tests; Sprint 55 adds baseline/quantization checks in `test_sprint53_balanced_training.py`)* |
| `python -m experiments.adapter.train53 plan --steps 48 --lr 1e-4` | Exit `0`; `all_families_paired: true`, `choice_counts: {"A": 48, "B": 48, "N": 48}`, `slice_steps: {"conflict": 12, "missing": 12, "prefix_distractor": 12, "property_switch": 12}`, `lr_start: 1e-05`, `lr_peak: 0.0001`, `lr_end: 1e-05`, `heldout_used: false`, `promotion_allowed: false`, `schedule_sha256: 90b9c00e56691dd1f213f84c85eaa83abcbe48b4e2ec1954171d3488e23ab245` |
| Adapter compatibility with `nf4._check_adapter` | Verified offline against `evaluate.APPROVED_BASES["qwen2.5-3b"]` |

## Sprint 40 12-Row Data Audit & Root-Cause Findings

Inspection of the exact 12 training rows used by Sprint 40 (`generate_partition("train")[:12]`, trained at batch size 1 with constant `lr=5e-4`) explains the held-out regression recorded in the external local handover artifact `qwen-nf4-comparison.json`:

| Metric | Sprint 40 (`train[:12]`) | Sprint 53 (`steps=48`, default) |
| --- | --- | --- |
| Slice counts | `conflict: 4`, `prefix_distractor: 3`, `property_switch: 3`, `missing: 2` | `12` families (`24` or `48` rows) per slice |
| Answer label counts | `N: 6`, `A: 3`, `B: 3` (only `2` `missing` rows) | Exact `1:1:1` (`A: 48`, `B: 48`, `N: 48`) |
| Unique families | `10` across `12` rows (unpaired individual rows) | `48` complete paired families with gradient accumulation |

Held-out `test_ood` NF4 diagnostics (from external local run artifact `qwen-nf4-adapter12-ood.json`, `384` rows) confirm positional/label bias rather than generalizable rule learning:
- `missing`: `60/64` rows flipped from `N` to `A` (`accuracy: 6.25%`, `both_orders: 3.13%`).
- `property_switch`: raw accuracy rose to `52.34%` (`A: 79`, `B: 20`, `N: 29`), but `both_orders` was only `18.75%` and `complete_groups` `9.38%`.
- `prefix_distractor`: `both_orders: 0.00%`, `complete_groups: 0.00%`.
- Measured NF4 evaluation wall-clock time: `91.8s` baseline (`0.239s/row`) and `97.2s` adapter (`0.253s/row`).
- Prompt character lengths: `train` `235–240` chars, `validation` `279–284` chars (well inside `MAX_TOKENS = 512`), confirming `TRAIN_SECONDS = 900` provides comfortable headroom for 24-, 48-, and 96-step runs.

## Verification Boundary

- Automated tests run strictly on CPU with no CUDA imports or live model weights.
- Live RTX 3050 CUDA execution of the 24-, 48-, and 96-step balanced runs is **pending manual execution on the laptop**.
- No held-out `test_iid` or `test_ood` rows are read by `train53`.
- No candidate is promoted, registered, or activated (`promotion_allowed: false`).

## Running the Guarded 24 / 48 / 96-Step Sweep on the RTX 3050 Laptop

> **Note:** `bitsandbytes` is not declared in `experiments/adapter/pyproject.toml`. Use the offline-provisioned `experiments/adapter/.venv/Scripts/python.exe` with `PYTHONPATH` pointing to the repository root, `src`, and the unpacked `bitsandbytes 0.48.2` directory instead of bare `uv run --offline --locked`.

Ensure AC power is connected (`power_plugged=True`), GPU temperature is below `78°C`, free VRAM is at least `3,600 MiB`, and free RAM is at least `6,144 MiB` (target `>= 7,500 MiB` so PyTorch + Qwen2.5-3B do not dip below `MIN_RAM` mid-run). Replace `MODEL_DIR`, `MANIFEST.json`, `BNB_DIR`, and `RUNS_DIR` with local paths outside the snapshot.

```powershell
$env:PYTHONPATH = "$PWD;$PWD\src;BNB_DIR"
$PY = "$PWD\experiments\adapter\.venv\Scripts\python.exe"

# 0. One-time offline provisioning if .venv is empty (reuse cached wheels; bitsandbytes is still supplied via BNB_DIR in PYTHONPATH)
# uv sync --offline --locked --cache-dir CACHE_DIR --project experiments/adapter --python 3.12

# 1. Inspect the 48-step balanced schedule (no GPU, no writes)
& $PY -m experiments.adapter.train53 plan --steps 48 --lr 1e-4

# 2. Run 24 steps (scores and stores the 384-row baseline validation once; ~4 min)
& $PY -m experiments.adapter.train53 run `
  --snapshot MODEL_DIR --manifest MANIFEST.json `
  --model-id Qwen/Qwen2.5-3B-Instruct --revision aa8e72537993ba99e69dfaafa59ed015b17504d1 `
  --output RUNS_DIR/s53-24-1e4 --steps 24 --lr 1e-4

# 3. Run 48 and 96 steps, reusing the NF4 384-row baseline validation (~5 min and ~7 min)
& $PY -m experiments.adapter.train53 run `
  --snapshot MODEL_DIR --manifest MANIFEST.json `
  --model-id Qwen/Qwen2.5-3B-Instruct --revision aa8e72537993ba99e69dfaafa59ed015b17504d1 `
  --output RUNS_DIR/s53-48-1e4 --steps 48 --lr 1e-4 `
  --baseline-validation RUNS_DIR/s53-24-1e4/report.json

& $PY -m experiments.adapter.train53 run `
  --snapshot MODEL_DIR --manifest MANIFEST.json `
  --model-id Qwen/Qwen2.5-3B-Instruct --revision aa8e72537993ba99e69dfaafa59ed015b17504d1 `
  --output RUNS_DIR/s53-96-1e4 --steps 96 --lr 1e-4 `
  --baseline-validation RUNS_DIR/s53-24-1e4/report.json

# 4. Compare candidates strictly on validation and write a Markdown summary
& $PY -m experiments.adapter.train53 compare `
  --reports RUNS_DIR/s53-24-1e4/report.json RUNS_DIR/s53-48-1e4/report.json RUNS_DIR/s53-96-1e4/report.json `
  --out-md RUNS_DIR/s53-comparison.md
```

### Post-Selection Held-Out Evaluation & Replay (Only If `recommended_candidate` Is Non-Null)

```powershell
# Export frozen splits into a clean temporary directory
& $PY -m experiments.adapter.evidence export RUNS_DIR/evidence

# Evaluate ONLY the single validation-selected winner on held-out test_ood and test_iid
& $PY -m experiments.adapter.evaluate --base-profile qwen2.5-3b --snapshot MODEL_DIR --nf4 `
  --adapter RUNS_DIR/WINNER/adapter --split test_ood --out RUNS_DIR/winner-ood.json

& $PY -m experiments.adapter.evaluate --base-profile qwen2.5-3b --snapshot MODEL_DIR --nf4 `
  --adapter RUNS_DIR/WINNER/adapter --split test_iid --out RUNS_DIR/winner-iid.json

# Verify independent NF4 replay reproducibility (requires a Python 3.12 env with both
# NOVA/pydantic and adapter CUDA dependencies installed; note that mixing Python 3.11
# root .venv\Lib\site-packages with Python 3.12 adapter .venv fails on pydantic_core ABI).
& $PY_312_COMBINED -B -m experiments.adapter.replay --dataset RUNS_DIR/evidence `
  --snapshot MODEL_DIR --adapter RUNS_DIR/WINNER/adapter --nf4 RUNS_DIR/winner-ood.json
```

*(Until a combined Python 3.12 environment is provisioned, verify the saved evaluation JSON record's integrity and recomputed scores offline using the root `.venv`: `.\.venv\Scripts\python.exe -c "from pathlib import Path; from nova.evaluation.run_record import load_record, verify_record; verify_record(load_record(Path('RUNS_DIR/winner-ood.json')), Path('RUNS_DIR/evidence'))"`.)*

Keep the adapter inactive until human review. Do not promote automatically.

## Review Sign-Offs

- **Dev Architect:** Clean separation between pure-Python `train53.py` and CUDA `train53_cuda.py`; reuses Sprint 40 guards and `nf4`-compatible `LORA_CONFIG`; `train40_cuda.py` and `nf4.py` untouched. **APPROVED**
- **Security Officer:** No network/cloud calls, no new dependencies, strict snapshot and output containment checks reused, no machine paths in `summary.md`, `heldout_used: false`, `promotion_allowed: false`, exclusive no-clobber writes. **APPROVED**
- **SDET Architect:** All 13 catalog test cases covered; `95 passed, 2 skipped, 35 subtests passed` across Sprint 53 and related suites (pre-Sprint-55 baseline); `plan` CLI verified. **APPROVED**
- **Product Owner:** Directly addresses the 12-step `missing` regression (−93.75 pp) and `A`-selection bias with balanced schedules, full 384-row validation selection, regression gates, and automated learning curves. **APPROVED**
