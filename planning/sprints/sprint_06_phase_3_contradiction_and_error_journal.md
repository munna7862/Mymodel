# Sprint 06: Contradiction Engine & Error Journal

## Sprint Metadata
* **Phase:** Phase 3 (Learning & Verification)
* **Sprint Goal:** Build the contradiction detection engine and persistent Error Journal to capture mistakes, perform root-cause analysis, and generate preventative rules.

---

## User Stories & Acceptance Criteria

### Story 6.1: Semantic Contradiction Detector
* **As a** Memory Manager,
* **I want to** detect conflicts between new claims and existing verified memories,
* **So that** outdated or falsified information is automatically marked `SUPERSEDED` or `CONTRADICTED`.
* **Acceptance Criteria:**
  1. Compares incoming assertion with retrieved top-k related memories.
  2. If direct contradiction exists and new evidence has higher confidence, marks older record `SUPERSEDED`.

### Story 6.2: Persistent Error Journal
* **As an** Agent Core,
* **I want to** record detected errors, user corrections, and hallucinations into an Error Journal,
* **So that** NOVA learns from mistakes without modifying foundation model weights.
* **Acceptance Criteria:**
  1. Table `error_journal`: `id`, `question`, `wrong_answer`, `correct_answer`, `cause`, `severity`, `prevention_rule`.
  2. Generates prevention rule strings injected into subsequent context prompts.

---

## Dev Deliverables & File Changes
* `src/nova/learning/contradiction.py`: `ContradictionDetector` engine.
* `src/nova/metacognition/error_journal.py`: `ErrorJournal` manager.
* `tests/unit/test_error_journal.py`: Contradiction and error handling unit tests.

---

## Definition of Done (DoD)
- [ ] Contradictions detected and handled safely.
- [ ] Error journal logging and prevention rule injection verified.
- [ ] 100% green test report.
