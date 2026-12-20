# Sprint 41 | Independent evaluation

Builds on Sprint 38 (#47, frozen evidence benchmark) and Sprint 42 (#48, promotion controls). Owner: Juno (Claude Duet). Reviewer: Kira (GPT Dot), coordinated on issue #46.

Goal: an evaluator that shares no code with the trainer and turns an evaluation into a record anyone can re-check, without letting that record unlock activation.

| Story | Acceptance |
| --- | --- |
| 41.1 Independent harness | `experiments/adapter/evaluate.py` scores the pinned base, optionally with an adapter, on one frozen held-out split (`test_iid` or `test_ood`) with its own constrained A/B/N forward pass. It imports nothing from `learn.py` or `diagnostics.py`, never trains and never writes into an adapter directory (static test). The model is a plug-in so the offline suite uses a fake scorer. |
| 41.2 Run record | One immutable canonical JSON record per run: evaluator identity and source digest, pinned base revision, file digests and choice-token ids, adapter digest (same algorithm as the registry, cross-checked), split and pinned digest, runtime device and versions read from the runtime, every prediction by row id, per-slice scores, timestamps, and a self-digest whose first 24 hex digits are the run id. Written atomically, never replaced. |
| 41.3 Verifier | `nova.evaluation.run_record` re-checks schema and self-digest, requires the base revision, file digests and choice-token ids (in order) to equal independently pinned values, checks the split file against its pinned digest, requires exact prediction-id coverage, and recomputes every score with an independent implementation of the family scoring. Errors never echo record content. |
| 41.4 Registry import and audit | `ModelRegistry.import_evaluation()` verifies and stores a record; `verify_report_record()` checks a report equals its stored record. Records are reproducibility evidence only: anyone who can write a record can recompute its digest, so real activation stays disabled (Sprint 42's default verifier), and a fabricated, freshly resealed record cannot activate a candidate (regression). |
| 41.5 Scope of the benchmark | The verifier maps Sprint 38 to one `source_selection` dimension, so the default policy stays INCONCLUSIVE for missing critical dimensions. Source selection never fills another dimension. |
| 41.6 Accept | Fake-model tests cover harness, record, verifier, import and the registry. Tampering tests cover predictions, scores, coverage, duplicates, split, base, tokens, device, timestamps, evaluator identity and extra fields. Full offline suite, Kira's review, a self-review pass and all required CI before merge. Real GPU runs are a separate manual step and are not claimed here. |

Enabling activation would need an operator-controlled evaluation boundary, for example a replay of the run on the operator's GPU that must reproduce the stored predictions. That is outside this batch.
