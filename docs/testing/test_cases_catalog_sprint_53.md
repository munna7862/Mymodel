# Sprint 53 Test Cases Catalog — Balanced 3B QLoRA Training & Regression Prevention

| ID | Story | Test Case | Expected Result |
| --- | --- | --- | --- |
| TC-53-01 | 53.1 | `balanced_family_schedule` for `steps` in `(24, 48, 96, 128)` | Exact `steps // 4` families per slice, exact 1:1:1 `A:B:N` counts, deterministic for same seed. |
| TC-53-02 | 53.1 | Paired source-order integrity inside every family step | Every batch has `>= 2` rows; `property_switch` and `prefix_distractor` batches have equal `A` and `B` counts; `conflict` and `missing` have only `N`. |
| TC-53-03 | 53.1 | Cycle ordering across seeds | Each 4-step cycle contains all 4 slices; slice order varies deterministically with seed. |
| TC-53-04 | 53.1 | Split isolation on `balanced_family_schedule` | `validation`, `test_iid`, and `test_ood` rows are refused with `ValueError`. |
| TC-53-05 | 53.1 | Hyperparameter validation (`steps`, `lr`) | Invalid step counts (e.g., 12, 50, 132) raise `Refused("invalid_steps")`; out-of-range or non-finite LRs raise `Refused("invalid_learning_rate")`. |
| TC-53-06 | 53.3 | `lr_multiplier` warmup + cosine decay | Warmup starts at `0.1`, reaches `1.0` at warmup end, decays monotonically to `0.1` at final step. |
| TC-53-07 | 53.2 | `stratified_validation_subset` | Returns exactly `32` validation rows (`8` per slice), sorted deterministically by `id`; refuses non-validation rows. |
| TC-53-08 | 53.2 | `evaluate_validation` completeness check | Accepts full 384-row `validation` split and computes accurate slice/overall/bias metrics; refuses partial (`validation[:12]`) or wrong-split rows. |
| TC-53-09 | 53.2 | `check_regression_gate` on 12-step failure profile, single-label collapse, low both-orders, and strong balanced candidate | Rejects missing collapse (`100% -> 6.25%`), `A`-bias (`156 A / 25 B`), `N`-collapse, low `prefix_distractor`, and low `both_orders`; accepts strong balanced candidate. |
| TC-53-10 | 53.4 | `compare_candidates` ranking, snapshot mismatch, all-fail case, and safety flags | Ranks passing candidates above failing ones; returns `recommended_candidate: None` when all fail; rejects mismatched snapshots; always sets `promotion_allowed: False` and `heldout_used: False`. |
| TC-53-11 | 53.4 | `render_comparison_markdown` | Emits ranking, per-slice, bias, loss-curve, and verdict tables without embedding local machine paths. |
| TC-53-12 | 53.4 | CLI `plan`, `compare` (including `--out-md` no-clobber), and `run` no-GPU refusal | `plan` emits valid JSON with zero writes; `compare` writes Markdown once and refuses overwrite; `run` returns exit code 2 without touching output when GPU unavailable. |
| TC-53-13 | 53.3 | Cross-check `train53` adapter metadata against `nf4._check_adapter` | Emitted `adapter_config.json` dict for `evaluate.APPROVED_BASES["qwen2.5-3b"]` passes `nf4._check_adapter` without error. |
