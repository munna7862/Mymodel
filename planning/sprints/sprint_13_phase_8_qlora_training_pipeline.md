# Sprint 13: 4-bit QLoRA Training Pipeline & Checkpointing

## Sprint Metadata
* **Phase:** Phase 8 (QLoRA Fine-Tuning Pipeline)
* **Sprint Goal:** Build the 4-bit QLoRA training engine using Hugging Face Transformers + PEFT (or Unsloth) optimized for the RTX 3050 6GB GPU, with checkpointing and adapter registry management.

---

## User Stories & Acceptance Criteria

### Story 13.1: 4-bit QLoRA Trainer Engine
* **As a** ML Engineer,
* **I want to** configure a 4-bit quantized QLoRA training pipeline,
* **So that** fine-tuning runs locally on 6GB VRAM without CUDA out-of-memory errors.
* **Acceptance Criteria:**
  1. Loads `Dolphin3.0-Qwen2.5-3b` in 4-bit NF4 with gradient checkpointing.
  2. Training hyperparameters: batch size = 1, gradient accumulation = 8–16, LoRA rank = 8/16, alpha = 16/32.
  3. Peak VRAM during training remains $\le 5.5\text{ GB}$.

### Story 13.2: Adapter Versioning & Checkpoints
* **As a** System,
* **I want to** save adapter weights and training telemetry to `models/candidates/nova-adapter-vX/`,
* **So that** candidate models can be benchmarked against the active champion.
* **Acceptance Criteria:**
  1. Saves adapter config, weights, loss logs, and dataset version hash.

---

## Dev Deliverables & File Changes
* `src/nova/training/qlora.py`: 4-bit QLoRA trainer engine.
* `src/nova/training/adapter_registry.py`: Candidate adapter manager.
* `scripts/train.py`: Standalone CLI training script.
* `tests/integration/test_qlora_pipeline.py`: Training smoke test on sample data.

---

## Definition of Done (DoD)
- [ ] Training run executes locally without VRAM overflow.
- [ ] Adapter saved to candidates directory with complete metadata.
- [ ] 100% green test suite.
