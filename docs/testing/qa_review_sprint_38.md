# Sprint 38: evidence dataset and leakage audit

[Plan, reviews and coordination](https://github.com/munna7862/Mymodel/issues/46).
Sprints 36–37 remain untouched. This benchmark uses original fictional facts only.
It does not ingest documents, download weights, run a model, or change NOVA runtime behavior.

From the repository root, with Python 3.12:

```sh
python -m experiments.adapter.evidence export sprint38-evidence
python -m experiments.adapter.evidence audit sprint38-evidence
python -m unittest discover -s tests/unit -p test_sprint38_evidence.py -v
```

Export creates a new directory atomically and refuses to replace an existing one.
Each partition has 384 prompts from 128 independent entity families: 32 each for
same-entity property switches, same-property prefix distractors, conflicting
evidence and missing evidence. Every question is asked in both source orders.
Conflicting and missing evidence map to N; cases with fully agreeing sources
about the requested fact are excluded. Two questions share the evidence in
each answerable family, so keeping a fixed source cannot solve the full group.

Training and IID-test wording intentionally match, but the names and facts
do not. Validation and OOD test each have their own wording. Both test digests
are pinned in code. Alphabetic name pools are disjoint; the auditor rejects
cross-partition containment, including the entity tokens reconstructed from
Sprint 36 and both seeds/probes of Sprint 37. Nesting within the prefix
distractor family is deliberate. IDs, provenance, split, family and labels
are stored for audit; only call `row.prompt()` for model input. Do not feed raw
exported rows to a model or select a checkpoint against the held-out sets.

The scorer requires exactly one A/B/N decision per row ID, reports each slice,
and treats one missed member as a failed entire family. Confidence intervals
bootstrap families, not individual prompts. The oracle must score 100%;
constant, entity-only, property-only and value-only controls fail at least one
targeted condition. These are dataset power checks, not a trained-model result.

The code review added a text-only oracle check on all 1,536 rendered prompts
and an independent intersection check against the sentences and facts generated
by the frozen Sprint 36/37 builders. Passing OOD covers one held-out wording,
not arbitrary paraphrase. The near-name test covers one suffix pattern, not a
general entity resolution benchmark. The audit recognizes the five benchmark
files; unrelated files in that directory are not scored.
