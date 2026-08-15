# Phase 8 Plan: QLoRA Fine-Tuning Pipeline & Adapter Registry

## 1. Executive Objective
Construct a 4-bit QLoRA training pipeline using Hugging Face Transformers + PEFT (or Unsloth) tailored specifically for 6GB VRAM on the NVIDIA RTX 3050, establishing adapter checkpointing, parameter versioning, and candidate adapter generation.

---

## 2. Technical Architecture & QLoRA Configuration
```text
           JSONL DATASET (From Phase 7)
                       │
                       ▼
             DOLPHIN 3B BASE WEIGHTS
            (BitsAndBytes 4-bit NF4)
                       │
                       ▼
           PEFT / UNSLOTH QLoRA TRAINER
  ├── LoRA Rank: 8 or 16 | Alpha: 16 or 32
  ├── Target Modules: q_proj, k_proj, v_proj, o_proj, gate_proj, up_proj, down_proj
  ├── Batch Size: 1 | Gradient Accumulation Steps: 8 - 16
  ├── Learning Rate: 2e-4 with cosine decay
  └── Max Sequence Length: 1024 - 2048 tokens
                       │
                       ▼
          NEW CANDIDATE ADAPTER CHECKPOINT
       (models/candidates/nova-adapter-vX/)
```

---

## 3. Scope & Deliverables
1. **QLoRA Trainer Engine (`src/nova/training/qlora.py`):**
   * Configurable training runner with automatic GPU memory clearing and gradient checkpointing.
2. **Adapter Registry & Storage (`src/nova/training/adapter_registry.py`):**
   * Manages `models/champion/`, `models/candidates/`, and `models/archive/`.
3. **Training Automation Script (`scripts/train.py` / `scripts/train.ps1`):**
   * CLI and programmatically invocable training runner with early stopping.
4. **VRAM Safety & Throttling:**
   * Dynamic batch/accumulation tuning to strictly prevent PyTorch CUDA Out Of Memory (OOM) errors.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] Complete test QLoRA training run executes on 50 sample pairs without triggering CUDA OOM on RTX 3050.
- [ ] VRAM during QLoRA training remains below 5.5 GB.
- [ ] Trained LoRA adapter is saved to `models/candidates/` with complete training metadata (loss, steps, dataset version).
- [ ] Automated tests verify checkpoint loading and inference with merged adapter.
