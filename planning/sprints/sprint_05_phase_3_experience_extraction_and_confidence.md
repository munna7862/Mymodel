# Sprint 05: Experience Extraction & Confidence Scoring

## Sprint Metadata
* **Phase:** Phase 3 (Learning & Verification)
* **Sprint Goal:** Implement continuous experience extraction from conversations and assign verifiable truth states with confidence ratings.

---

## User Stories & Acceptance Criteria

### Story 5.1: Conversational Experience Extraction
* **As an** Agent Core,
* **I want to** extract discrete, atomic factual assertions and user preferences from conversation turns,
* **So that** learning happens organically after each interaction.
* **Acceptance Criteria:**
  1. `ExperienceExtractor` parses raw dialogues into structured JSON claims.
  2. Identifies subject, predicate, object, confidence rating, and source context.

### Story 5.2: Knowledge State Classifier
* **As a** Verifier,
* **I want to** classify assertions into truth states (`OBSERVED`, `VERIFIED`, `PROBABLE`, `HYPOTHESIS`, `SIMULATION`),
* **So that** unverified guesses or dreams are never confused with factual reality.

---

## Dev Deliverables & File Changes
* `src/nova/learning/extractor.py`: `ExperienceExtractor` implementation.
* `src/nova/learning/verifier.py`: `TruthStateClassifier`.
* `tests/unit/test_experience_extraction.py`: Assertion extraction and state classification tests.

---

## Definition of Done (DoD)
- [ ] Atomic assertions extracted with confidence and source tags.
- [ ] 100% test pass rate.
