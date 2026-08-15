# Sprint 17: Champion vs Candidate Model Registry & Promotion/Rollback

## Sprint Metadata
* **Phase:** Phase 10 (Model Evaluation & Rollback)
* **Sprint Goal:** Implement the promotion and rollback controller that compares candidate metrics against the active champion, executing atomic file swaps on promotion or instant rollbacks on regression.

---

## User Stories & Acceptance Criteria

### Story 17.1: Comparative Promotion Logic
* **As a** Model Registry,
* **I want to** evaluate candidate benchmark scores against the active champion model,
* **So that** promotion only occurs if the candidate demonstrates measurable improvement without critical regressions.
* **Acceptance Criteria:**
  1. Promotion Rule: Overall score improvement $\ge +3.0\%$, Factuality regression $< 2.0\%$, Simulation separation = 100%.
  2. If criteria are met, candidate is promoted; otherwise, candidate is archived/discarded.

### Story 17.2: Atomic Promotion & Instant Rollback Controller
* **As a** DevOps Subsystem,
* **I want to** perform atomic filesystem updates when promoting or rolling back models,
* **So that** Ollama and the FastAPI server experience zero downtime or corrupted model states.
* **Acceptance Criteria:**
  1. Swaps `models/champion/` directory atomically.
  2. Updates local Ollama Modelfile reference.
  3. Reverts instantly to previous champion if runtime errors occur post-promotion.

---

## Dev Deliverables & File Changes
* `src/nova/training/promotion.py`: Promotion & rollback controller.
* `src/nova/training/model_registry.py`: Ledger tracking model versions and benchmark metrics.
* `tests/integration/test_promotion_rollback.py`: Tests simulating promotion pass and regression rollback.

---

## Definition of Done (DoD)
- [ ] Promotion and rollback logic fully automated and verified.
- [ ] Zero state corruption during simulated failures.
- [ ] 100% green test report.
