# Sprint 41 acceptance cases

All in `tests/unit/test_sprint_41_independent_evaluation.py`, offline, with a fake scorer.

- Pinned inputs agree with their sources: split digests with Sprint 38, base revision and file digests with `pilot.py`, choice tokens with the Sprint 37 report. The harness and registry artifact digests agree on a nested directory and a single file. The independent family scorer equals Sprint 38's on random predictions for both held-out splits.
- The harness imports nothing from the trainer and contains no training or saving calls. Train, validation and unknown splits are refused. Scorer output with the wrong shape, count or a NaN is refused. Oracle records score 1.0 complete groups and constant-A records 0. Records are written once in canonical bytes.
- A genuine record verifies and maps to a `controlled_evaluation` report with the runtime device, adapter digest, a single `source_selection` dimension and the run duration.
- Resealed tampering fails: a flipped prediction, an edited score, a missing or duplicated prediction, a swapped or unknown split, a blank device, equal start and finish, a malformed adapter digest, a different evaluator, reordered or changed choice tokens, a different base revision or file digest, and an extra field. Errors don't echo record content. An unresealed edit fails the self-digest. A split file that differs from its pin fails.
- Import stores verified records only. A report that differs from its record in device, score or artifact digest fails the audit check.
- On a default registry, hand-built controlled reports and a fabricated record that passes import and audit both fail to activate a candidate. Reports built from genuine records stay INCONCLUSIVE because critical dimensions are missing.
