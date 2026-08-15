# Sprint 13: 4-bit QLoRA Training Pipeline & Candidate Adapter Registry

## Sprint Metadata
- **Phase:** Phase 8 (QLoRA Fine-Tuning Pipeline)
- **Sprint Goal:** Build a reproducible QLoRA pipeline for the Hugging Face Dolphin 3B model within the measured RTX 3050 6GB envelope.

## Critical Model Boundary

```text
Inference: Ollama GGUF
Training:  Hugging Face safetensors → 4-bit NF4 → QLoRA
```

Never train directly from GGUF.

## User Stories & Acceptance Criteria

### Story 13.1: Conservative QLoRA Trainer
Initial configuration:
- LoRA rank: `8`
- alpha: `16`
- dropout: `0.05`
- micro-batch: `1`
- gradient accumulation: `8`
- max sequence length: `1024`
- target modules initially: `q_proj`, `k_proj`, `v_proj`, `o_proj`

Higher settings are experimental and must be validated against actual VRAM.

### Story 13.2: Reproducible Training
Record:
- base model ID/revision/hash;
- dataset version/hash;
- tokenizer/chat template;
- configuration;
- optimizer/scheduler;
- steps/loss;
- validation metrics;
- CUDA/PyTorch versions;
- timestamps.

Support checkpoint resume.

### Story 13.3: Candidate Registry
Save only under:
`models/candidates/`

Keep:
`models/champion/` immutable during training.

## Dev Deliverables
- `src/nova/training/qlora.py`
- `src/nova/training/adapter_registry.py`
- `scripts/train.py`
- `scripts/train.ps1`
- `tests/integration/test_qlora_pipeline.py`

## Definition of Done
- [ ] 50-sample smoke training completes without OOM.
- [ ] Peak training VRAM is measured.
- [ ] Adapter reload works.
- [ ] Resume works.
- [ ] Model/dataset/config metadata is complete.
- [ ] Champion is never overwritten.
- [ ] 100% green tests.

The smoke run proves pipeline functionality, not model improvement.
