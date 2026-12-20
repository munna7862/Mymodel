# Sprint 41 | Independent evaluation review

**Evaluation runs now leave a record anyone can re-check, and none of it can activate a model.** The harness shares no code with the trainer, the verifier recomputes every score from stored predictions against the pinned split, base and choice tokens, and the registry can import and audit records.

[Plan](../../planning/sprints/sprint_41_plan.md) · [Tests](test_cases_catalog_sprint_41.md) · [Coordination](https://github.com/munna7862/Mymodel/issues/46)

## Kira's plan review

- **Records can be recomputed by whoever writes them.** Agreed. Records are documented and treated as reproducibility evidence. Sprint 42's default verifier still refuses every report, and a regression shows a fabricated, resealed, perfectly scoring record imports and passes the audit check but cannot activate a candidate.
- **Pinned inputs.** Split digests, base revision, base file digests and the ordered choice-token ids are pinned in `src/nova` and cross-checked against Sprint 38, `pilot.py` and the Sprint 37 report. Reordered or unknown token ids are refused, because they would swap labels.
- **Exact coverage and scope.** Missing, extra and duplicate prediction ids are refused. Source selection maps to its own dimension and never fills a critical one.

## Limits

No real model was run. `torch_scorer` follows the Sprint 37 forward pass but has only been exercised through its interface; its first GPU run is a manual step on the RTX 3050. The evaluator source digest is recorded but not pinned, so it changes with every edit to `evaluate.py`.
