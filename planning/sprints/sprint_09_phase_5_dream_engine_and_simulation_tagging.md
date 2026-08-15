# Sprint 09: Dream Generator & Simulation Isolation

## Sprint Metadata
* **Phase:** Phase 5 (Dream & Simulation Engine)
* **Sprint Goal:** Build the autonomous dream simulator with strict metadata isolation (`status = "SIMULATION"`) preventing any leakage into factual memory.

---

## User Stories & Acceptance Criteria

### Story 9.1: Dream Scenario Generator
* **As an** Agent,
* **I want to** synthesize past memories and novelty seeds into creative "what-if" counterfactual scenarios,
* **So that** I can explore conceptual ideas during idle periods.
* **Acceptance Criteria:**
  1. Dream scenarios generated within token limit (`max_tokens: 3000`).
  2. Every generated dream explicitly tagged with `status: SIMULATION`.

### Story 9.2: Database & Retrieval Isolation Guardrails
* **As a** Safety Architect,
* **I want to** enforce absolute database-level separation of dreams from factual knowledge,
* **So that** dreams can never accidentally be recalled as verified facts during conversation.
* **Acceptance Criteria:**
  1. SQLite queries filter `WHERE is_simulation = 0` by default.
  2. Unit tests verify factual queries return 0 dream records.

---

## Dev Deliverables & File Changes
* `src/nova/dreams/generator.py`: Dream scenario generator.
* `src/nova/dreams/simulator.py`: Constrained simulation runner.
* `src/nova/memory/isolation.py`: Database isolation filters.
* `tests/unit/test_dream_isolation.py`: Tests proving zero simulation leakage into factual retrieval.

---

## Definition of Done (DoD)
- [ ] Dream generator functional and bounded.
- [ ] Isolation tests pass 100% with zero factual contamination.
