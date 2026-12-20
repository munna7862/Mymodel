# Sprint 36 | Measured LoRA training pilot

The [engineering review](../../docs/reviews/nova-review-0d70ed6.md) calls for real adapter weights, resource measurements and comparison to a baseline. Sprint 35 delivered online research. Establish the missing paired baseline here.

| Story | Acceptance |
| --- | --- |
| 36.1 Isolate the experiment | Use a pinned, small pretrained causal language model with local safetensors and a separate optional environment. No user data, daemon changes, production promotion or changes to simulated trainers. |
| 36.2 Measure baseline | Use a deterministic labelled evidence task with disjoint training and evaluation examples. Record accuracy, citation choice, abstention, latency and memory on the same cases before and after. |
| 36.3 Train real low-rank weights | Bound batch, steps, sequence length, concurrency, memory, power and GPU temperature. Fail closed on missing telemetry or pressure. Save adapter tensors and reload for comparison. |
| 36.4 Verify | Record hashes, parameters, measured results and limits. Test failures and scoring offline, run independent technical and security reviews, regression and remote checks before human merge. |

This experiment measures evidence selection on supplied passages. It does not evaluate general knowledge, end-to-end retrieval or 3B QLoRA readiness.
