# Sprint 10: Dream Reflection & Hypothesis Queue

## Sprint Metadata
* **Phase:** Phase 5 (Dream & Simulation Engine)
* **Sprint Goal:** Implement the dream reflection stage that extracts meaningful insights from simulations and routes them as `HYPOTHESIS` candidates into the research queue.

---

## User Stories & Acceptance Criteria

### Story 10.1: Dream Reflection & Insight Extractor
* **As a** Metacognitive Engine,
* **I want to** analyze completed dream simulations for novel insights or unresolved questions,
* **So that** useful hypotheses are preserved for future structured inquiry.
* **Acceptance Criteria:**
  1. `DreamConsolidator` extracts 1–3 key hypotheses per dream session.
  2. Assigns initial state `HYPOTHESIS` with confidence $\le 0.50$.

### Story 10.2: Hypothesis Queue Integration
* **As an** Orchestrator,
* **I want to** enqueue validated dream hypotheses into the multi-agent research queue,
* **So that** they can be investigated rigorously in Phase 6.

---

## Dev Deliverables & File Changes
* `src/nova/dreams/consolidator.py`: Dream reflection and hypothesis generator.
* `src/nova/learning/hypothesis_queue.py`: Research queue manager.
* `tests/unit/test_dream_reflection.py`: Tests for hypothesis extraction and queue routing.

---

## Definition of Done (DoD)
- [ ] Dream insights converted into hypotheses with appropriate confidence tags.
- [ ] 100% test pass rate.
