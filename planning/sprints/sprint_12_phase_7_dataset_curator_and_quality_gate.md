# Sprint 12: Training Dataset Curator, Provenance & Quality Gate

## Sprint Metadata
- **Phase:** Phase 7 (Training Dataset Curation & Gate)
- **Sprint Goal:** Build a conservative, versioned training-data pipeline with provenance, privacy filtering, deduplication and protected evaluation splits.

## User Stories & Acceptance Criteria

### Story 12.1: Candidate Collector & Provenance
Eligible sources include:
- verified corrections;
- high-quality conversations;
- validated tool traces;
- research summaries with provenance;
- structured reasoning conclusions;
- simulation reflections only when explicitly labeled.

Do not blindly collect hidden/raw chain-of-thought.

### Story 12.2: Privacy & Quality Gate
Before training:
- filter credentials/secrets/PII according to project policy;
- require provenance;
- score quality;
- reject unsupported or unresolved claims.

A fixed `confidence >= 0.85` is not sufficient by itself. Verification state and evidence must also satisfy the policy.

### Story 12.3: Deduplication & Mixture Governor
- Near-duplicate threshold starts at `0.92` and is configurable.
- Synthetic data hard cap: `<=20%` of the final mixture.
- Enforce the cap across the whole dataset, not per batch.

### Story 12.4: Protected Dataset Splits
Create:
`train`, `validation`, `test`.

Validation/test manifests and hashes are protected from autonomous training.

## Dev Deliverables
- `src/nova/training/candidate_collector.py`
- `src/nova/training/quality_gate.py`
- `src/nova/training/dataset.py`
- dataset manifest/versioning
- `tests/unit/test_dataset_curator.py`

## Definition of Done
- [ ] Every sample has provenance.
- [ ] Privacy/secrets filter is tested.
- [ ] Synthetic cap cannot be bypassed.
- [ ] Protected validation/test sets cannot enter training.
- [ ] Dataset is reproducible from manifest/hash.
- [ ] 100% test pass rate.
