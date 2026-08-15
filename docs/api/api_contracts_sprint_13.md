# API Contracts & Schemas — Sprint 13: 4-bit QLoRA Training & Candidate Registry

## Document Metadata
- **Sprint:** Sprint 13 (Phase 8: QLoRA Fine-Tuning Pipeline)
- **Author:** Dev Architect & Senior SDE
- **Subsystem:** `nova.training`

---

## 1. QLoRA Training Configuration Schema (`QLoRAConfig`)

```json
{
  "base_model_name_or_path": "cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
  "base_model_revision": "main",
  "chat_template": "chatml",
  "quantization_type": "nf4",
  "use_double_quant": true,
  "compute_dtype": "bfloat16",
  "lora_r": 8,
  "lora_alpha": 16,
  "lora_dropout": 0.05,
  "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj"],
  "micro_batch_size": 1,
  "gradient_accumulation_steps": 8,
  "max_seq_length": 1024,
  "learning_rate": 0.0002,
  "weight_decay": 0.01,
  "warmup_ratio": 0.03,
  "lr_scheduler_type": "cosine",
  "optimizer_type": "paged_adamw_8bit",
  "gradient_checkpointing": true,
  "max_vram_gb": 5.5,
  "device": "auto",
  "max_steps": 50,
  "logging_steps": 5,
  "save_steps": 25,
  "eval_steps": 25,
  "seed": 42
}
```

---

## 2. Training Run Manifest Schema (`TrainingRunManifest`)

```json
{
  "run_id": "run-candidate-qlora-1723719000",
  "candidate_id": "candidate-qlora-1723719000",
  "created_at_utc": "2026-08-15T09:25:00.000Z",
  "completed_at_utc": "2026-08-15T09:25:35.000Z",
  "status": "COMPLETED",
  "base_model_name_or_path": "cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
  "base_model_revision": "main",
  "base_model_hash": "a1b2c3d4e5f6...",
  "dataset_name_or_path": "curated_dataset_samples_50",
  "dataset_version": "1.0.0",
  "dataset_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "sample_count": 50,
  "token_count": 7500,
  "config": { "...": "..." },
  "total_trainable_parameters": 655360,
  "total_model_parameters": 3090000000,
  "trainable_percent": 0.0212,
  "hardware_environment": {
    "os": "Windows 11",
    "machine": "AMD64",
    "python": "3.11.16",
    "cuda_available": false
  },
  "peak_vram_mb": 2975.0,
  "average_step_time_ms": 12.4,
  "total_training_time_sec": 35.2,
  "initial_loss": 2.76,
  "final_loss": 1.34,
  "loss_history": [
    { "step": 1, "loss": 2.76, "learning_rate": 0.0001 },
    { "step": 25, "loss": 1.95, "learning_rate": 0.0002 },
    { "step": 50, "loss": 1.34, "learning_rate": 0.00001 }
  ],
  "validation_metrics": {
    "eval_loss": 1.41,
    "perplexity": 4.10
  },
  "checkpoint_history": [
    "models/candidates/candidate-qlora-1723719000/checkpoint-25",
    "models/candidates/candidate-qlora-1723719000"
  ],
  "resumed_from_checkpoint": null,
  "manifest_sha256": "4b227777d4dd1fc61c6f884f48641d02b4d121d3fd328cb08b5531fcacdabf8a"
}
```

---

## 3. Candidate Metadata Schema (`CandidateMetadata`)

```json
{
  "candidate_id": "candidate-qlora-1723719000",
  "base_model_name_or_path": "cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
  "base_model_revision": "main",
  "status": "REGISTERED",
  "created_at_utc": "2026-08-15T09:25:00.000Z",
  "updated_at_utc": "2026-08-15T09:25:35.000Z",
  "total_steps": 50,
  "initial_loss": 2.76,
  "final_loss": 1.34,
  "peak_vram_mb": 2975.0,
  "total_training_time_sec": 35.2,
  "eval_loss": 1.41,
  "perplexity": 4.10,
  "adapter_dir": "models/candidates/candidate-qlora-1723719000",
  "manifest_sha256": "4b227777d4dd1fc61c6f884f48641d02b4d121d3fd328cb08b5531fcacdabf8a",
  "adapter_files": [
    "adapter_config.json",
    "adapter_model.bin",
    "trainer_state.json",
    "training_run_manifest.json"
  ],
  "tags": ["qlora", "4bit-nf4", "sprint-13"],
  "notes": null
}
```

---

## 4. Exceptions Contract

| Exception Class | Inherits From | Trigger Condition | Status Code / Action |
| :--- | :--- | :--- | :--- |
| `ModelBoundaryError` | `QLoRAError` | Attempted training directly on GGUF files or formats other than Hugging Face safetensors. | Terminate with boundary violation alert. |
| `VRAMBudgetExceededError` | `QLoRAError` | Pre-flight memory estimate or active GPU allocation breaches `max_vram_gb` ($5.5\text{ GB}$). | Abort before CUDA OOM occurs. |
| `CheckpointCorruptionError` | `QLoRAError` | Checkpoint directory is missing `adapter_config.json`, `trainer_state.json`, or weights. | Reject resume operation. |
| `ChampionImmutabilityError` | `AdapterRegistryError` | Any operation attempting to write, modify, or overwrite `models/champion/`. | Halt write and raise security alarm. |
| `SecurityViolationError` | `AdapterRegistryError` | Path traversal (`..`, slashes) or directory escaping detected. | Reject operation immediately. |
| `CandidateExistsError` | `AdapterRegistryError` | Candidate ID already registered without explicit `overwrite=True`. | Reject registration. |
| `CandidateNotFoundError` | `AdapterRegistryError` | Query or load operation on non-existent candidate ID. | Return 404 / raise error. |
