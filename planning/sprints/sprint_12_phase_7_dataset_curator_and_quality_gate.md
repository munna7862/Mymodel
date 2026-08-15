# Sprint 12: Training Dataset Curator & Quality Gate

## Sprint Metadata
* **Phase:** Phase 7 (Training Dataset Curation & Gate)
* **Sprint Goal:** Build the candidate training data extractor, deduplication filter, quality gate, synthetic data ratio governor, and JSONL dataset builder.

---

## User Stories & Acceptance Criteria

### Story 12.1: Candidate Data Collector & Quality Gate
* **As a** Training Engine,
* **I want to** filter conversation turns, verified error corrections, and reasoning chains,
* **So that** only high-confidence ($\ge 0.85$), verified data enters the training queue.
* **Acceptance Criteria:**
  1. Deduplicates near-identical pairs using embedding similarity threshold ($\ge 0.92$).
  2. Rejects any item marked as unverified or unconfirmed simulation.

### Story 12.2: Synthetic Data Cap & JSONL Exporter
* **As an** AI Safety Architect,
* **I want to** enforce a hard cap on model-generated synthetic data ($\le 20\%$ of training mixture),
* **So that** recursive model collapse and error amplification are prevented.
* **Acceptance Criteria:**
  1. Exports validated records to `data/training/nova_vX.jsonl` in Alpaca/ShareGPT format.
  2. Emits a data distribution report before every training run.

---

## Dev Deliverables & File Changes
* `src/nova/training/candidate_collector.py`: Candidate collector.
* `src/nova/training/quality_gate.py`: Quality filter and deduplicator.
* `src/nova/training/dataset.py`: JSONL dataset builder.
* `tests/unit/test_dataset_curator.py`: Deduplication, quality gate, and synthetic cap tests.

---

## Definition of Done (DoD)
- [ ] Clean JSONL dataset produced with provenances.
- [ ] Synthetic cap strictly enforced.
- [ ] 100% test pass rate.
