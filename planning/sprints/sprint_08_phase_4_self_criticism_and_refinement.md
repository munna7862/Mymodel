# Sprint 08: Metacognition & Self-Criticism Refinement

## Sprint Metadata
* **Phase:** Phase 4 (Autonomous Thought Engine)
* **Sprint Goal:** Implement the self-critic auditing prompt to search for unsupported assumptions, circular reasoning, and simulation leakage before persisting thought conclusions.

---

## User Stories & Acceptance Criteria

### Story 8.1: Self-Critic Auditor
* **As a** Metacognitive Layer,
* **I want to** evaluate draft thoughts against strict criteria (assumptions, bias, evidence strength),
* **So that** flawed conclusions are rejected or adjusted with lower confidence ratings.
* **Acceptance Criteria:**
  1. `SelfCritic` generates counterarguments and scores reasoning quality.
  2. Penalizes thoughts referencing simulation memories without explicit context.

### Story 8.2: Multi-Step Thought Refinement Pipeline
* **As an** Orchestrator,
* **I want to** run draft thoughts through $\text{MAIN} \rightarrow \text{CRITIC} \rightarrow \text{ALTERNATIVE} \rightarrow \text{FINAL}$,
* **So that** only high-integrity thoughts survive to long-term memory.

---

## Dev Deliverables & File Changes
* `src/nova/metacognition/self_critic.py`: Self-critic auditor and prompt template.
* `src/nova/metacognition/refinement.py`: Multi-step thought refiner.
* `tests/unit/test_self_critic.py`: Unit tests for bias detection and score adjustment.

---

## Definition of Done (DoD)
- [ ] Self-critic catches circular logic and lowers confidence scores.
- [ ] Refinement pipeline tested and green.
