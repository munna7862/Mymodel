# Phase 8 Plan: QLoRA Fine-Tuning Pipeline & Adapter Registry

## 1. Executive Objective

Build a reproducible 4-bit QLoRA pipeline for Dolphin 3B that can generate candidate adapters on a 6 GB RTX 3050.

## 2. Model Separation

Inference:

```text
Ollama GGUF
```

Training:

```text
Hugging Face Dolphin3.0-Qwen2.5-3b
→ 4-bit NF4
→ PEFT/Unsloth
→ LoRA adapter
```

Never train directly from GGUF.

## 3. Initial Configuration

Start conservatively:

```text
LoRA rank: 8
alpha: 16
dropout: 0.05
micro-batch: 1
gradient accumulation: 8
max sequence length: 1024
```

Test higher settings only after measuring VRAM.

Target modules begin with:

```text
q_proj
k_proj
v_proj
o_proj
```

Expand to MLP modules only if the benchmark shows a reason and VRAM permits it.

Learning rate and scheduler must be configurable rather than hard-coded as universally correct.

## 4. Checkpointing

Every run records:

```text
base model identifier
base model hash/revision
dataset version/hash
configuration
optimizer
scheduler
steps
loss
validation metrics
CUDA/PyTorch versions
timestamp
```

## 5. Candidate Registry

```text
models/
  champion/
  candidates/
  archive/
```

Never overwrite the champion during training.

## 6. Sprint 13A

- training environment;
- model loader;
- quantization;
- tokenizer/chat template.

## 7. Sprint 13B

- QLoRA trainer;
- checkpointing;
- resume support;
- VRAM monitoring.

## 8. Sprint 13C

- adapter registry;
- candidate metadata;
- inference loading test.

## 9. Acceptance Gate

- [ ] 50-sample smoke training completes without OOM.
- [ ] Training VRAM is measured, not merely assumed.
- [ ] Target operating ceiling remains configurable and leaves system headroom.
- [ ] Adapter checkpoint reload works.
- [ ] Training is resumable.
- [ ] Dataset/model hashes are recorded.
- [ ] Candidate never overwrites champion.
- [ ] 100% Phase 8 tests pass.

The 50-sample run proves pipeline functionality, not model improvement.
