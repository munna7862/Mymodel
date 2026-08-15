# Sprint 05: Experience Extraction, Provenance & Verification State

## Sprint Metadata
- **Phase:** Phase 3 (Learning & Verification)
- **Sprint Goal:** Convert interactions into structured claims without treating model confidence as truth.

## User Stories & Acceptance Criteria

### Story 5.1: Atomic Experience Extraction
Extract structured claims containing:
- subject;
- predicate;
- object;
- provenance;
- source type;
- confidence;
- evidence references.

Do not automatically convert every conversation statement into durable knowledge.

### Story 5.2: Knowledge State Classifier
Support explicit states such as:
`OBSERVED`, `VERIFIED`, `PROBABLE`, `HYPOTHESIS`, `SIMULATION`, `UNKNOWN`, `CONTRADICTED`, `SUPERSEDED`.

Keep these separate from numeric confidence.

### Story 5.3: Verification Policy
A model-generated statement cannot verify itself merely because its confidence is high.

Verification source types include:
- user correction;
- existing verified memory;
- local tool;
- external source;
- multi-agent evidence.

## Dev Deliverables
- `src/nova/learning/extractor.py`
- `src/nova/learning/verifier.py`
- provenance/evidence schemas
- `tests/unit/test_experience_extraction.py`

## Definition of Done
- [ ] Atomic claims extracted.
- [ ] Confidence and verification state are separate.
- [ ] Provenance is mandatory.
- [ ] Unsupported claims remain uncertain.
- [ ] Simulation cannot become VERIFIED directly.
- [ ] 100% test pass rate.
