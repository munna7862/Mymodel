# Pull Request: Sprint 15 — Closed-Loop Idle Autonomous Training & User Interruption (Phase 9)

## Branch: `feature/sprint-15-autonomous-training-loop` $\rightarrow$ `main`

### Summary of Changes
Sprint 15 delivers the closed-loop autonomous background training orchestrator, cooperative user interruption handler, resource reclamation engine, interruption latency budget tracker, and crash recovery subsystem (`src/nova/scheduler/` and `src/nova/training/`):

1. **Autonomous Training Orchestrator (`training_scheduler.py`)**:
   - Implements the complete closed-loop pipeline: `IDLE_CONFIRMED` -> `CURATING` -> `VALIDATING` -> `TRAINING` -> `CHECKPOINTING` -> `PHASE 10 HANDOFF`.
   - Strictly enforces **Champion Model Immutability**: Champion adapter in `models/champion/` is read-only; all candidate checkpoints and metadata write exclusively to `models/candidates/<candidate_id>`.
   - Enforces **Phase 10 Non-Promotion Guarantee**: Candidate adapters are registered under status `REGISTERED` with full lineage, metadata, and evaluation metrics, preventing unvetted automatic promotions.
   - Seamlessly handles edge cases: insufficient samples skip training gracefully; Quality Gate rejections abort runs cleanly.

2. **Cooperative User Interruption & Resource Reclamation (`interrupt_handler.py` & `qlora.py`)**:
   - Implements thread-safe cooperative cancellation tokens via `TrainingInterruptHandler`.
   - User keyboard/mouse input or interactive chat requests immediately signal cancellation.
   - `QLoRATrainer.train()` checks cancellation tokens after each gradient step, saving a clean resumable checkpoint (`checkpoint-<step>`) and persisting run manifests before halting.
   - Immediately executes hardware resource reclamation (`torch.cuda.empty_cache()`, `torch.cuda.ipc_collect()`, `gc.collect()`) and restores user inference capacity (`is_inference_ready()`).
   - Tracks and asserts interruption latency against configured SLA ($\le 2500$ ms).

3. **Crash Recovery & Resumption Engine (`training_scheduler.py`)**:
   - `resume_training()` detects partial candidate runs, restores optimizer and step state from the latest valid checkpoint, and completes training.
   - `recover_from_crash()` scans candidate storage, quarantines empty or corrupt folders into `models/candidates/quarantine/`, and verifies champion model integrity.

4. **Configuration & Documentation**:
   - `config/scheduler.yaml`: Adds `training_scheduler` configuration block with SLA, batching, and step limits.
   - `docs/api/api_contracts_sprint_15.md`: Schemas, enums, and service contracts.
   - `docs/architecture/autonomous_training_loop.md`: System blueprints and state machine diagrams.
   - `docs/testing/test_cases_catalog_sprint_15.md` & `docs/testing/qa_review_sprint_15.md`: Pre-dev test catalog and QA Quality Gate review.
   - `docs/security/security_audit_sprint_15.md`: Security & AI Safety audit sign-off.
   - `docs/product/po_acceptance_review_sprint_15.md`: Product Owner release authorization.

---

### Verification & Quality Gate
- **Sprint 15 Test Suite:** 21/21 passed cleanly (`tests/unit/test_interrupt_handler.py`, `tests/unit/test_training_scheduler.py`, `tests/integration/test_idle_training_loop.py`).
- **Full Project Regression Suite:** 331 passed, 0 failed, 7 skipped across all 338 collected test cases in 39.62s.
- **Security Audit:** Approved with zero vulnerabilities (`docs/security/security_audit_sprint_15.md`).
- **Product Owner Review:** Approved and authorized for release (`docs/product/po_acceptance_review_sprint_15.md`).

---

### Multi-Persona Sign-Off Matrix
- [x] **Scrum Master**: Sprint planning & task breakdown verified.
- [x] **SDET Architect**: Pre-dev test cases catalog & 100% green test suite.
- [x] **Dev Architect / Senior SDE**: Modular architecture & strict type safety.
- [x] **Security & AI Safety Officer**: Concurrency safety, CUDA deallocation & champion immutability barriers.
- [x] **Product Owner**: User stories & acceptance criteria sign-off.
- [x] **DevOps Engineer**: Clean git commit history & PR artifact packaging.
