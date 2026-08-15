# Security & AI Safety Audit — Sprint 13: 4-bit QLoRA Training Pipeline & Candidate Adapter Registry

## Document Metadata
- **Sprint:** Sprint 13 (Phase 8: QLoRA Fine-Tuning Pipeline)
- **Auditor:** Security & AI Safety Officer
- **Status:** APPROVED / SIGNED OFF
- **Audit Date:** 2026-08-15

---

## 1. Executive Summary
The Security & AI Safety Officer has audited the 4-bit QLoRA Fine-Tuning Pipeline and Candidate Adapter Registry (`src/nova/training/qlora.py`, `src/nova/training/adapter_registry.py`, and `scripts/train.py`).

The audit evaluated model boundary enforcement (safetensors vs GGUF), hardware VRAM circuit breakers, champion model immutability firewalls, directory traversal prevention, adapter integrity verification, and training manifest cryptographic provenance. **All security gates passed with zero critical or high-severity vulnerabilities.**

---

## 2. Threat Modeling & Security Controls

### A. Champion Model Immutability & Replacement Firewall
- **Vulnerability Vector:** Unauthorized model replacement, corruption, or unintentional weight overwrite of production champion models (`models/champion/`) during candidate training or adapter export.
- **Audit Findings:**
  - `CandidateAdapterRegistry` and `QLoRATrainer` incorporate strict champion isolation firewalls (`_ensure_champion_protected()` and `_validate_path_safety()`).
  - Any attempt to target `models/champion/` or escape `models/candidates/` immediately aborts the operation and raises `ChampionImmutabilityError`.
  - All candidate adapter artifacts and metadata indices are restricted exclusively to `models/candidates/<candidate_id>/`.

### B. Path Traversal & Injection Defense in Candidate IDs
- **Vulnerability Vector:** Malicious or malformed candidate identifiers (e.g. `../../models/champion`, `../system`) designed to escape directory boundaries or execute arbitrary file overwrites.
- **Audit Findings:**
  - Strict regex validation (`^[a-zA-Z0-9_-]+$`) in `CandidateMetadata` rejects all directory traversal tokens (`..`, `/`, `\`).
  - Path resolution checks (`_validate_path_safety()`) verify that resolved canonical paths start strictly with the base candidate directory.

### C. Model Boundary & Format Enforcement
- **Vulnerability Vector:** Direct fine-tuning attempted against GGUF quantized models, leading to tensor corruption, memory crashes, or corrupted quantization weights.
- **Audit Findings:**
  - `QLoRAConfig` strictly checks `base_model_name_or_path` and raises `ModelBoundaryError` if any `.gguf` extension or identifier is detected.
  - Enforces explicit architectural boundary:
    ```text
    Inference : Ollama GGUF
    Training  : Hugging Face safetensors -> 4-bit NF4 -> QLoRA
    ```

### D. Hardware & VRAM Circuit Breaker (OOM & Denial of Service Defense)
- **Vulnerability Vector:** Unbounded batch sizes, excessive sequence lengths, or unmonitored VRAM allocation causing host driver crashes or CUDA Out-Of-Memory kernel Panics on RTX 3050 6GB.
- **Audit Findings:**
  - Pre-flight VRAM estimation calculates memory requirements before GPU tensor allocation.
  - Per-step hardware telemetry monitors VRAM allocation and enforces a hard ceiling of $5.5\text{ GB}$. If breached, `VRAMBudgetExceededError` halts execution safely.
  - Gradient checkpointing is enabled by default to minimize activation memory overhead.

### E. Cryptographic Lineage & Provenance Verification
- **Vulnerability Vector:** Untracked, unverified adapter weights or model poisoning where trained weights cannot be traced to training data, hyperparameters, or base model revisions.
- **Audit Findings:**
  - Every training run generates `training_run_manifest.json` containing base model ID/hash, dataset SHA-256 hash, hyperparameter configs, loss history, system environment info, and a composite SHA-256 manifest fingerprint.
  - Checkpoint state files (`adapter_config.json`, `trainer_state.json`, `adapter_model.bin`) are verified before adapter reloading or resume operations.

---

## 3. Security Checklist & Sign-Off

| Security Gate | Status | Verification Notes |
| :--- | :--- | :--- |
| Champion Immutability Firewall | Passed | Direct writes and overlaps with `models/champion/` blocked. |
| Path Traversal Defense | Passed | Strict alphanumeric regex and canonical path containment. |
| Model Boundary Enforcement | Passed | Direct GGUF training rejected with `ModelBoundaryError`. |
| Hardware VRAM Circuit Breaker | Passed | Hard ceiling ($5.5\text{ GB}$) and pre-flight estimation enforced. |
| Cryptographic Lineage Manifest | Passed | SHA-256 provenance manifest generated for every run. |
| Adapter Integrity Verification | Passed | Adapter reload checks PEFT config and weight tensors. |

**Verdict:** **APPROVED** — Cleared for Phase 5 test automation and quality gate execution.
