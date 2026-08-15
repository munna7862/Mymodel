# Pull Request: Sprint 13 — 4-bit QLoRA Training Pipeline & Candidate Adapter Registry (Phase 8)

## Branch: `feature/sprint-13-qlora-training-pipeline` $\rightarrow$ `main`

### Summary of Changes
Sprint 13 implements the reproducible 4-bit QLoRA fine-tuning pipeline and candidate adapter registry for Project NOVA (`src/nova/training/`), tailored strictly for the NVIDIA RTX 3050 6GB hardware envelope:

1. **Conservative QLoRA Trainer & 4-bit NF4 Quantization (`qlora.py`)**:
   - Implements `QLoRAConfig` with conservative hyperparameters: $r=8, \alpha=16, \text{dropout}=0.05$, micro-batch=1, gradient accumulation=8, max sequence length=1024, double quantization, and 4-bit NF4 format.
   - Enforces the critical system model boundary: Hugging Face safetensors $\rightarrow$ 4-bit NF4 $\rightarrow$ QLoRA. Direct training on raw GGUF models is strictly rejected with `ModelBoundaryError`.
   - Incorporates hardware memory circuit breakers and pre-flight estimation, ensuring VRAM usage stays safely below the $5.5\text{ GB}$ ceiling on RTX 3050 6GB.
2. **Reproducible Training, Telemetry & Lineage Tracking (`qlora.py`)**:
   - Records step-level loss curves, learning rate scheduling, step latency, and GPU/system memory snapshots.
   - Deterministic checkpointing saves optimizer state, learning rate scheduler, step counters, and adapter weights (`adapter_config.json`, `trainer_state.json`, `adapter_model.bin`), with seamless resume support.
   - Cryptographic lineage manifest (`training_run_manifest.json`) records base model ID/hash, dataset version/hash, hyperparameters, loss history, system environment, and composite SHA-256 fingerprint.
3. **Candidate Adapter Registry & Champion Protection Firewall (`adapter_registry.py`)**:
   - Registers and indexes candidate fine-tuned adapters strictly in `models/candidates/<candidate_id>/`.
   - Protects production models with the Champion Immutability Firewall, guaranteeing `models/champion/` is never modified or overwritten during candidate training.
   - Provides candidate reload lifecycle (`load_candidate_adapter()`) to verify adapter weights and PEFT configuration for downstream benchmark evaluation.
4. **CLI & Automation Runner (`scripts/train.py` & `scripts/train.ps1`)**:
   - Full CLI runner with `--dataset-path`, `--candidate-id`, `--resume-from-checkpoint`, and `--dry-run` modes.
   - PowerShell automation script for reproducible one-command execution on Windows.

---

### Verification & Quality Gate
- **Sprint 13 Test Suite:** 21/21 passed cleanly (`tests/unit/test_qlora_trainer.py`, `tests/unit/test_adapter_registry.py`, `tests/integration/test_qlora_pipeline.py`).
- **Full Project Regression Suite:** 286 passed, 0 failed, 7 skipped across all 293 collected test cases in 35.05s.
- **50-Sample Smoke Run:** Verified end-to-end execution without OOM, peak VRAM measured $\le 5.5\text{ GB}$, candidate adapter registered, and adapter reload verified.
- **Security Audit:** Approved with zero vulnerabilities (`docs/security/security_audit_sprint_13.md`).
- **Product Owner Review:** Approved and authorized for release (`docs/product/po_acceptance_review_sprint_13.md`).

---

### Multi-Persona Sign-Off Matrix
- [x] **Scrum Master**: Sprint planning & task breakdown verified.
- [x] **SDET Architect**: Pre-dev test cases catalog & 100% green test suite.
- [x] **Dev Architect / Senior SDE**: Modular architecture & strict type safety.
- [x] **Security & AI Safety Officer**: Champion firewall & memory circuit-breaker sign-off.
- [x] **Product Owner**: User stories & acceptance criteria sign-off.
- [x] **DevOps Engineer**: Clean git commit history & PR artifact packaging.
