# Phase 7 Plan: Training Dataset Curator & Provenance Gate

## 1. Executive Objective

Build the first gate between NOVA's experiences and model-weight training.

The default policy is conservative:

> memory is not automatically training data.

## 2. Data Pipeline

```text
Eligible experiences
       ↓
Candidate collector
       ↓
PII/secrets filter
       ↓
Provenance validation
       ↓
Quality scoring
       ↓
Deduplication
       ↓
Mixture governor
       ↓
Train/validation/test split
       ↓
Versioned dataset
```

## 3. Training Candidate Sources

Allowed candidates:

- verified corrections;
- high-quality conversations;
- validated tool traces;
- research summaries with provenance;
- concise reasoning conclusions;
- error-to-correction pairs;
- simulation reflections only when explicitly labeled.

Do not dump raw hidden chain-of-thought into the training corpus.

## 4. Synthetic Data

Initial cap:

```text
synthetic <= 20%
```

The cap applies to the final training mixture, not merely the current batch.

Track source lineage for every sample.

## 5. Dataset Mixture

Starting target:

```text
30% conversations
20% reasoning/conclusions
15% error corrections
10% tool traces
10% research
10% emotional/context reasoning
5% simulation reflections
```

Treat this as a configurable starting distribution, not an optimization claim.

## 6. Deduplication

Use embedding similarity plus normalized text fingerprints.

Initial near-duplicate threshold:

```text
cosine similarity >= 0.92
```

Make threshold configurable and test it against known duplicates and legitimate near-neighbors.

## 7. Dataset Splitting

Every dataset version must contain:

```text
train
validation
test
```

The evaluation/test set must be protected from autonomous training.

This is critical for Phase 10.

## 8. Sprint 12A

- candidate collector;
- provenance;
- privacy/secrets filter.

## 9. Sprint 12B

- quality gate;
- deduplication;
- mixture governor.

## 10. Sprint 12C

- versioning;
- fixed validation/test split;
- dataset manifests and hashes.

## 11. Acceptance Gate

- [ ] JSONL is schema-valid.
- [ ] Provenance exists for every sample.
- [ ] Synthetic cap cannot be bypassed.
- [ ] Validation/test data cannot enter training automatically.
- [ ] Duplicate filter passes known fixtures.
- [ ] No private credentials or excluded content enter the dataset.
- [ ] Dataset manifest is reproducible.
- [ ] 100% Phase 7 tests pass.
