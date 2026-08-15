# Sprint 13: 4-bit QLoRA Training Pipeline & Candidate Adapter Registry

## Sprint Metadata
- **Phase:** Phase 8 (QLoRA Fine-Tuning Pipeline)
- **Sprint:** Sprint 13
- **Goal:** Build a reproducible 4-bit QLoRA training pipeline for the Hugging Face Dolphin 3B model within the measured RTX 3050 6GB envelope and manage candidate adapters in an immutable registry.
- **Active Branch:** `feature/sprint-13-qlora-training-pipeline`
- **Pull Request:** [#14 (feat(training): Sprint 13 - 4-bit QLoRA Training Pipeline & Candidate Adapter Registry)](https://github.com/munna7862/Mymodel/pull/14)

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-13-qlora-training-pipeline`
- [x] Initialize central sprint tracker `task.md` with granular sub-tasks, memory limits, and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Pre-Development Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [x] Draft `docs/testing/test_cases_catalog_sprint_13.md` covering:
  - **Conservative QLoRA Trainer & 4-bit NF4 Quantization:**
    - 4-bit NF4 quantization config verification (BitsAndBytesConfig / Double Quantization / bfloat16 / fp16 compute).
    - LoRA configuration bounds (rank=8, alpha=16, dropout=0.05, micro-batch=1, grad_accum=8, seq_len=1024, target_modules=[q_proj, k_proj, v_proj, o_proj]).
    - Model boundary enforcement (HF safetensors -> 4-bit NF4 -> QLoRA; reject training on raw GGUF).
    - Hardware & VRAM circuit breakers (strict RTX 3050 6GB boundary, memory monitor, OOM prevention).
  - **Reproducible Training & Lineage Tracking:**
    - Comprehensive metadata recording (base model ID/revision/hash, dataset version/hash, tokenizer/chat template, optimizer/scheduler, steps/loss curves, validation metrics, PyTorch/CUDA versions, timestamps).
    - Deterministic checkpointing and resume mechanism from step N.
  - **Candidate Adapter Registry & Champion Immutability:**
    - Adapter registration and persistence restricted strictly to `models/candidates/`.
    - Immutability assertions ensuring `models/champion/` is never modified or overwritten during candidate training.
    - Adapter reload & validation lifecycle (loading base model + candidate LoRA adapter, verifying inference readiness).
  - **Smoke Pipeline & CLI Execution:**
    - Synthetic 50-sample smoke training pass executing end-to-end without CUDA OOM.
    - CLI runner (`scripts/train.py` & `scripts/train.ps1`) argument parsing, config overrides, and error exits.
- [x] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [x] **Story 13.1: Conservative QLoRA Trainer & Quantization Engine**
  - [x] Implement `src/nova/training/qlora.py`:
    - `QLoRAConfig` and `TrainingArguments` schemas with conservative defaults.
    - Model loader with 4-bit NF4 quantization (`bitsandbytes` integration with device mapping and CPU offload safety).
    - Gradient checkpointing, LoRA target module injection, and optimizer/scheduler setup.
    - VRAM tracking and thermal/memory guardrails during training steps.
- [x] **Story 13.2: Reproducible Training, Checkpointing & Provenance**
  - [x] Implement training loop with step-level telemetry, loss logging, and evaluation metrics.
  - [x] Implement checkpoint persistence with resume capability (saving optimizer state, scheduler, step counter, adapter weights, and manifest).
  - [x] Generate comprehensive training lineage manifest (`training_run_manifest.json`).
- [x] **Story 13.3: Candidate Adapter Registry & Storage Governance**
  - [x] Implement `src/nova/training/adapter_registry.py`:
    - Candidate adapter directory structure under `models/candidates/<candidate_id>/`.
    - Champion protection firewall: explicitly verify `models/champion/` is never written to or overwritten during training.
    - Adapter metadata indexing, validation, and adapter reload helper (`load_candidate_adapter()`).
- [x] **Story 13.4: Training CLI & Automation Scripts**
  - [x] Implement `scripts/train.py` CLI runner supporting configuration flags, dry-run mode, dataset paths, resume checkpoints, and candidate naming.
  - [x] Implement `scripts/train.ps1` PowerShell automation script for reproducible one-command smoke runs on Windows.
  - [x] Export training subpackage in `src/nova/training/__init__.py`.
- [x] **Technical Documentation & Dev Review**
  - [x] Draft `docs/api/api_contracts_sprint_13.md` and `docs/architecture/qlora_training_pipeline.md`.
  - [x] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards`.

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [x] Audit model artifact integrity, path traversal prevention in adapter loading/saving, and candidate directory permissions.
- [x] Verify champion immutability guardrails to prevent unauthorized model replacement or poisoned adapter injection.
- [x] Audit dataset loader and tokenization pipelines for prompt injection or maliciously oversized input vectors.
- [x] Document audit report in `docs/security/security_audit_sprint_13.md` and issue security sign-off.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [x] Implement integration tests in `tests/integration/test_qlora_pipeline.py`.
- [x] Implement unit tests for quantization config, adapter registry, resume logic, and champion protection in `tests/unit/test_qlora_trainer.py` and `tests/unit/test_adapter_registry.py`.
- [x] Verify 50-sample smoke training run completes without OOM and adapter reloads cleanly.
- [x] Run full project test suite and verify 100% green pass rate without regressions.
- [x] Conduct formal **Test Automation Quality Gate Review** and submit report: `docs/testing/qa_review_sprint_13.md`.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [x] Verify all User Stories (13.1, 13.2, 13.3) against Definition of Done:
  - 50-sample smoke training completes without OOM within RTX 3050 6GB envelope.
  - Peak training VRAM is measured and documented.
  - Adapter reload works seamlessly.
  - Resume from checkpoint works cleanly.
  - Model/dataset/config metadata is complete.
  - `models/champion/` is immutable and never overwritten.
  - 100% green tests.
- [x] Authorize sprint release and hand off to DevOps Engineer: `docs/product/po_acceptance_review_sprint_13.md`.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [x] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_13.md`.
- [x] Verify clean git state with atomic conventional commit messages.
- [x] Push `feature/sprint-13-qlora-training-pipeline` branch to remote origin.
- [x] Submit GitHub Pull Request summary for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 13 kicked off on isolated branch `feature/sprint-13-qlora-training-pipeline`. Central sprint tracker initialized. Please draft the Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_13.md`. | RESOLVED — Test Cases Catalog completed. |
| 2 | SDET Architect | Dev Architect | Test Cases Catalog committed. Ready for production implementation of QLoRA training pipeline and Candidate Adapter Registry. | RESOLVED — Implementation delivered. |
| 3 | Dev Architect | Security Officer | Implementation of `qlora.py`, `adapter_registry.py`, `train.py`, and `train.ps1` completed. Dev Technical Code Review passed. Requesting security audit. | RESOLVED — Security audit completed with APPROVED sign-off. |
| 4 | Security Officer | SDET Architect | Security audit passed. Champion firewall and memory limits verified. Ready for QA test automation and Quality Gate. | RESOLVED — 21/21 Sprint 13 tests passed, 286/286 full suite green. |
| 5 | SDET Architect | Product Owner | 100% green execution report delivered. Handing over for PO Acceptance Review. | RESOLVED — PO Acceptance Review APPROVED. |
| 6 | Product Owner | DevOps Engineer | Sprint 13 features approved and release authorized. Cleared for PR packaging and git push. | RESOLVED — PR artifact created, branch committed and pushed. |

---

## Definition of Done (DoD) Checklist
- [x] 50-sample smoke training completes without OOM on RTX 3050 6GB.
- [x] Peak training VRAM is measured and recorded in metrics.
- [x] Adapter reload works seamlessly.
- [x] Training resume from saved checkpoint works deterministically.
- [x] Model, dataset, and training configuration metadata is comprehensive and complete.
- [x] Champion model/weights remain strictly immutable (`models/champion/` never modified).
- [x] 100% test pass rate across the full project test suite (286 passed, 7 skipped, 0 failed).
- [x] Quadruple-review sign-offs complete (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [x] Feature branch pushed to GitHub with PR artifact drafted and submitted.
