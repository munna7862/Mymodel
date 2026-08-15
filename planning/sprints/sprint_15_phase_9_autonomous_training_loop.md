# Sprint 15: Closed-Loop Idle Autonomous Training & User Interruption

## Sprint Metadata
* **Phase:** Phase 9 (Autonomous Idle Training)
* **Sprint Goal:** Implement the full idle training loop orchestrator (freeze champion $\rightarrow$ curate $\rightarrow$ train $\rightarrow$ benchmark) with instantaneous user interruption handling.

---

## User Stories & Acceptance Criteria

### Story 15.1: Idle Autonomous Training Orchestrator
* **As an** Autonomous Subsystem,
* **I want to** execute the closed-loop training sequence during verified idle conditions,
* **So that** NOVA improves its weights without manual human intervention.
* **Acceptance Criteria:**
  1. Freezes active champion model.
  2. Ingests curated dataset from Phase 7.
  3. Runs QLoRA training from Phase 8.
  4. Saves candidate adapter for Phase 10 evaluation.

### Story 15.2: Instantaneous User Interruption Handler
* **As a** User,
* **I want** NOVA to immediately pause background training when I open chat,
* **So that** my conversational queries are answered instantly without GPU resource contention.
* **Acceptance Criteria:**
  1. Incoming chat signal immediately triggers `pause_training()`.
  2. Training state checkpointed cleanly to disk.
  3. Releases VRAM within $< 1500\text{ ms}$ to serve user interaction.

---

## Dev Deliverables & File Changes
* `src/nova/scheduler/training_scheduler.py`: Closed-loop training orchestrator.
* `src/nova/scheduler/interrupt_handler.py`: Signal listener and rapid VRAM release handler.
* `tests/integration/test_idle_training_loop.py`: Tests for complete loop and simulated user interruption.

---

## Definition of Done (DoD)
- [ ] End-to-end idle training loop operates autonomously.
- [ ] User interrupt suspends training and frees VRAM within 1.5 seconds.
- [ ] 100% green test report.
