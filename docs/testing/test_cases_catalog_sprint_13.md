# Test Cases Catalog — Sprint 13: 4-bit QLoRA Training Pipeline & Candidate Adapter Registry

## Document Metadata
- **Sprint:** Sprint 13 (Phase 8: QLoRA Fine-Tuning Pipeline)
- **Author:** SDET Architect
- **Target Deliverables:**
  - `src/nova/training/qlora.py`
  - `src/nova/training/adapter_registry.py`
  - `scripts/train.py`
  - `scripts/train.ps1`
  - `src/nova/training/__init__.py`
  - `tests/unit/test_qlora_trainer.py`
  - `tests/unit/test_adapter_registry.py`
  - `tests/integration/test_qlora_pipeline.py`
- **Execution Target:** 100% Hermetic Unit & Integration Test Automation

---

## 1. Scope & Test Strategy Overview
The test strategy for Sprint 13 establishes rigorous verification for the conservative 4-bit QLoRA fine-tuning pipeline and candidate adapter registry:

1. **Conservative QLoRA Trainer & 4-bit NF4 Quantization (`qlora.py`)**:
   - **4-bit NF4 Quantization Configuration:** Verifies `BitsAndBytesConfig` / NF4 quantization parameters (double quantization enabled, bfloat16/fp16 compute dtype, 4-bit normal float).
   - **LoRA Configuration Bounds:** Enforces conservative defaults for RTX 3050 6GB (rank=8, alpha=16, dropout=0.05, micro-batch=1, gradient_accumulation=8, max_seq_length=1024, target_modules=["q_proj", "k_proj", "v_proj", "o_proj"]).
   - **Model Boundary Enforcement:** HF safetensors $\rightarrow$ 4-bit NF4 $\rightarrow$ QLoRA. Explicitly rejects direct training on GGUF files with descriptive `ModelBoundaryError`.
   - **Hardware & VRAM Circuit Breakers:** Enforces memory ceiling ($5.5\text{ GB}$ maximum allocation on 6GB card) and pre-flight VRAM estimation/checks to prevent CUDA OOM crashes.

2. **Reproducible Training & Lineage Tracking (`qlora.py`)**:
   - **Comprehensive Lineage Manifest:** Generates `training_run_manifest.json` recording base model ID/hash, dataset version/hash, tokenizer/chat template, hyperparameter configs, optimizer/scheduler, step-level loss curves, validation metrics, PyTorch/CUDA environment telemetry, and UTC timestamps.
   - **Deterministic Checkpointing & Resume:** Validates saving and restoring training state (optimizer state, lr scheduler, step counter, loss history, and LoRA adapter weights) from step $N$ to resume training smoothly.

3. **Candidate Adapter Registry & Champion Immutability (`adapter_registry.py`)**:
   - **Isolated Storage:** Candidate adapters are strictly saved under `models/candidates/<candidate_id>/`.
   - **Champion Protection Firewall:** Enforces absolute immutability of `models/champion/`. Any attempt to write, overwrite, or mutate the champion model directory during training raises `ChampionImmutabilityError`.
   - **Adapter Lifecycle & Reload:** Tests `load_candidate_adapter()` to verify that base model + candidate adapter weights can be reloaded and instantiated for candidate evaluation.

4. **Training CLI Runner & Smoke Execution (`scripts/train.py` & `scripts/train.ps1`)**:
   - **CLI Interface:** Verifies CLI flag parsing (`--dataset-path`, `--candidate-id`, `--max-steps`, `--micro-batch-size`, `--grad-accum`, `--seq-len`, `--lora-r`, `--lora-alpha`, `--resume-from-checkpoint`, `--dry-run`).
   - **Dry-Run Validation:** Validates dataset schema, model boundary, and memory budgets without initiating training.
   - **50-Sample Smoke Run:** Executes a synthetic 50-sample training pass end-to-end verifying loss convergence, zero memory leaks, and clean artifact persistence.

---

## 2. Test Cases Catalog

### Category A: Conservative QLoRA Configuration & Model Boundaries
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-QLORA-01** | Conservative Default Configuration | Default `QLoRAConfig()` initialization. | `lora_r=8`, `lora_alpha=16`, `lora_dropout=0.05`, `micro_batch_size=1`, `gradient_accumulation_steps=8`, `max_seq_length=1024`, `target_modules=["q_proj", "k_proj", "v_proj", "o_proj"]`. | Positive (Happy Path) |
| **TC-QLORA-02** | 4-bit NF4 Quantization Config | Quantization parameters validation. | `quant_type="nf4"`, `use_double_quant=True`, `compute_dtype="bfloat16"` or `"float16"`. | Positive (Quantization) |
| **TC-QLORA-03** | Model Boundary Guardrail — Reject GGUF Training | Pass `.gguf` file path or GGUF identifier to trainer. | Trainer rejects with `ModelBoundaryError`: "Direct training from GGUF is forbidden. Use Hugging Face safetensors base model." | Negative (Boundary Gate) |
| **TC-QLORA-04** | Valid HF Safetensors Base Model Accepted | Pass valid HF repo ID (e.g. `cognitivecomputations/Dolphin3.0-Qwen2.5-3b`) or local directory. | Accepted and verified as compliant with HF training pipeline. | Positive (Model Boundary) |
| **TC-QLORA-05** | VRAM Circuit Breaker Exceeded | Pre-flight memory estimate or active VRAM exceeds `max_vram_gb` ($5.5\text{ GB}$). | Trainer raises `VRAMBudgetExceededError` or aborts before CUDA OOM occurs. | Boundary / Safety Gate |
| **TC-QLORA-06** | Gradient Checkpointing Enabled by Default | Initialize QLoRA trainer with default config. | `gradient_checkpointing=True` enabled to optimize activation memory on 6GB VRAM. | Positive (VRAM Optimization) |

---

### Category B: Reproducible Training, Telemetry & Lineage Manifest
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-TRAIN-01** | Step-by-Step Training Execution & Loss Curve | 10-step / 50-step training loop on curated dataset. | Executes steps, logs loss decreasing or fluctuating normally, updates telemetry. | Positive (Training Loop) |
| **TC-TRAIN-02** | Training Telemetry & VRAM Tracking | Active training step execution. | Telemetry records `step`, `loss`, `learning_rate`, `step_time_ms`, `vram_allocated_mb`, `ram_used_gb`. | Positive (Telemetry) |
| **TC-TRAIN-03** | Lineage Manifest Generation (`training_run_manifest.json`) | Completed training run. | Manifest created containing base model ID/hash, dataset version/hash, tokenizer info, hyperparameters, loss history, system info, and UTC timestamp. | Positive (Lineage) |
| **TC-TRAIN-04** | Checkpoint Creation & Saving | Trainer configured with `save_steps=10`. | Saves checkpoint directory `checkpoint-10/` with adapter weights, optimizer state, scheduler state, step count, and metadata. | Positive (Checkpointing) |
| **TC-TRAIN-05** | Training Resume from Checkpoint | Trainer initialized with `resume_from_checkpoint="checkpoint-10"`. | Restores optimizer state, scheduler, step counter (resuming at step 11), and loss history seamlessly. | Positive (Resume) |
| **TC-TRAIN-06** | Corrupted Checkpoint Detection | Checkpoint directory with missing adapter weights or invalid metadata. | Raises `CheckpointCorruptionError` with descriptive message. | Negative (Integrity) |

---

### Category C: Candidate Adapter Registry & Champion Immutability
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-REG-01** | Candidate Adapter Registration | Valid adapter directory and metadata. | Candidate registered in `models/candidates/<candidate_id>/` with metadata indexed in `candidate_registry.json`. | Positive (Registration) |
| **TC-REG-02** | Candidate Listing & Retrieval | Registry with multiple registered candidates. | `list_candidates()` returns all candidates; `get_candidate(id)` returns specific candidate metadata. | Positive (Catalog) |
| **TC-REG-03** | Champion Protection Firewall — Direct Write Attempt | Code attempts to register or save adapter directly into `models/champion/`. | Registry raises `ChampionImmutabilityError` and blocks write operation. | Invariant / Security Firewall |
| **TC-REG-04** | Champion Protection Firewall — Path Traversal Attempt | `candidate_id="../champion"` or path traversing outside `models/candidates/`. | Registry sanitizes/validates path and raises `SecurityViolationError` or `ChampionImmutabilityError`. | Security / Firewall |
| **TC-REG-05** | Candidate Adapter Reload & Verification | Registered candidate adapter. | `load_candidate_adapter(candidate_id)` loads base model and attaches adapter, verifying readiness for evaluation. | Positive (Adapter Reload) |
| **TC-REG-06** | Duplicate Candidate Registration Conflict | Attempt to overwrite existing candidate without `overwrite=True`. | Registry raises `CandidateExistsError`. | Negative (Integrity) |
| **TC-REG-07** | Safe Candidate Deletion | Deleting a candidate by ID. | Candidate directory removed and index updated without affecting other candidates or champion. | Positive (Lifecycle) |

---

### Category D: CLI Automation & 50-Sample Smoke Run
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-CLI-01** | CLI Argument Parsing Happy Path | `scripts/train.py --dataset-path data.json --candidate-id test-01 --max-steps 50`. | Parses arguments and initializes `QLoRATrainer` with correct overrides. | Positive (CLI Interface) |
| **TC-CLI-02** | CLI Dry-Run Mode | `scripts/train.py --dry-run --dataset-path data.json`. | Validates dataset, verifies model boundary and VRAM budget, prints summary, and exits with code 0 without training. | Positive (Dry Run) |
| **TC-CLI-03** | CLI Invalid Dataset Path Error | `scripts/train.py --dataset-path nonexistent.json`. | Exits with error code 1 and human-readable error message. | Negative (CLI Error) |
| **TC-CLI-04** | 50-Sample End-to-End Smoke Training Pass | 50 curated samples from `DatasetCurator`, training for 50 steps. | Pipeline executes end-to-end, peak VRAM measured $\le 5.5\text{ GB}$, candidate adapter saved, manifest written, adapter reload verified. | Integration / Smoke Gate |
| **TC-CLI-05** | PowerShell Script Runner Validation | `scripts/train.ps1 -DatasetPath ... -DryRun`. | Script executes cleanly, passes arguments, and handles exit codes. | Positive (Automation) |

---

## 3. SDET Quality Gate Acceptance Criteria
- [ ] 100% test cases implemented in automated test suites:
  - `tests/unit/test_qlora_trainer.py`
  - `tests/unit/test_adapter_registry.py`
  - `tests/integration/test_qlora_pipeline.py`
- [ ] 0 skipped, 0 failing, 0 flaky tests.
- [ ] Full regression suite passes cleanly across all existing project tests ($\ge 265$ baseline + new tests).
- [ ] Formal Test Automation Quality Gate Review submitted with 100% green execution report.
