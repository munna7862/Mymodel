# Sprint 36 acceptance report

**Decision — retain the experiment and reject the candidate for promotion.** Both the base model and reloaded adapter selected A on every held-out case. A constant first-source prediction gets six of 18 correct on this balanced set. The trial demonstrates training and reload on the target laptop. It provides no evidence of improved source selection.

See the [plan](../../planning/sprints/sprint_36_plan.md), [test catalogue](test_cases_catalog_sprint_36.md), [reproduction instructions](../../experiments/adapter/README.md) and [machine-readable results](../../reports/sprint_36_adapter.json).

## Paired results

| Measure | Base | Reloaded adapter |
| --- | ---: | ---: |
| Overall accuracy | 6/18 | 6/18 |
| Correct source on answerable questions | 6/12 | 6/12 |
| Correct abstention | 0/6 | 0/6 |
| Median time per decision | 108.726 ms | 120.620 ms |
| Peak allocated GPU memory during evaluation | 265.56 MiB | 273.99 MiB |

There were zero gains and zero regressions in correctness. The candidate took 11.894 ms longer at the median in this single run. The sample is too small for general latency or model quality claims.

## Hardware and artifacts

- An RTX 3050 Laptop GPU with 6 GiB ran 48 single-example AdamW steps on SmolLM2-135M-Instruct. The base model was frozen. The trial recorded 26.47 seconds after setup. The driver and dependency setup time is excluded.
- Across 112 telemetry samples the peak was 45 °C. Minimum available RAM was 4,376 MiB and minimum free VRAM was 4,613 MiB. Peak PyTorch reservation was 318 MiB. The guards check between operations and cannot interrupt a stalled driver call.
- The 187,432-byte local `models/pilot-36/adapter_model.safetensors` contains 24 tensors and 46,080 parameters. The report identifies the exact revision and adapter digests. Binary artifacts are excluded from Git.
- The saved adapter reproduced all 18 in-memory predictions on a fresh base. The separate CPU verifier checked both file hashes, scores and matrix shapes. All 12 scaled updates were nonzero with Frobenius norms from 0.7652 to 2.5537.
- This is a small FP16 LoRA experiment. The 3B production model, simulated QLoRA pipeline, application dependencies and promotion registry are unchanged. Do not infer production quality, general reasoning, or 3B training capacity from this trial.

## Review and follow-up

The original implementation combined training and inference memory peaks. Independent review requested paired measurements before the hardware trial. The revised script resets allocation peaks after each warmup and retains the overall reservation peak separately.

For a subsequent trial, use a separate validation set to investigate the constant first-source response, include swapped source order and evaluate the selected configuration once on fresh held-out questions. Require useful abstention and an improvement over a constant predictor before considering promotion.

## Acceptance gates

The Dev Architect and Security Officer approved revision `8c94955` after independently reproducing the CPU artifact checks. SDET recorded 841 passed, eight hardware tests deselected and six deprecation warnings with unhandled thread exceptions treated as failures. The GPU experiment ran separately. Product acceptance covers the measured experiment and rejects deployment of the candidate.
