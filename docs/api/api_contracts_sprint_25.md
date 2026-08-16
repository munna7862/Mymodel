# Sprint 25: API & Schema Contracts

## Domain: Live Ollama Hot-Reloading, Direct Preference Optimization (DPO) & Automated Canary Rollback

---

### 1. DPO Preference Dataset Schemas (`nova.training.models`)

#### `DPOPreferencePair`
```json
{
  "id": "pair_a1b2c3d4",
  "prompt": "Context or instruction prompt...",
  "chosen": "Verified and aligned preferred answer...",
  "rejected": "Erroneous or flawed answer...",
  "source": "error_journal",
  "margin_score": 0.85,
  "created_at_utc": "2026-08-16T08:45:00Z",
  "metadata": {
    "entry_id": "993a4bc0-...",
    "cause": "factual_inaccuracy",
    "severity": "medium"
  }
}
```

#### `DPOTrainingConfig`
```json
{
  "base_model_name_or_path": "nchapman/dolphin3.0-qwen2.5:3b",
  "output_dir": "models/dpo_adapter",
  "beta": 0.1,
  "learning_rate": 0.00005,
  "epochs": 3,
  "batch_size": 1,
  "gradient_accumulation_steps": 4,
  "max_vram_gb": 4.0,
  "use_4bit": true,
  "lora_r": 16,
  "lora_alpha": 32,
  "lora_dropout": 0.05
}
```

---

### 2. Hot-Reloading & Modelfile Schemas (`nova.training.models`)

#### `ModelfileConfig`
```json
{
  "base_model": "nchapman/dolphin3.0-qwen2.5:3b",
  "adapter_path": "models/dpo_adapter/candidate_dpo_champion/adapter_model.safetensors",
  "system_prompt": "You are Nova, an autonomous cognitive research assistant.",
  "parameters": {
    "temperature": 0.7,
    "top_p": 0.9,
    "num_ctx": 4096
  }
}
```

#### `HotReloadResult`
```json
{
  "success": true,
  "model_tag": "nova-champion:latest",
  "probe_latency_ms": 124.5,
  "error": null,
  "timestamp_utc": "2026-08-16T08:46:12Z",
  "details": {}
}
```

---

### 3. Canary Telemetry & Rollback Schemas (`nova.training.models`)

#### `CanarySummary`
```json
{
  "model_tag": "nova-champion:latest",
  "total_probes": 15,
  "avg_ttft_ms": 45.2,
  "avg_tokens_per_sec": 28.6,
  "avg_latency_ms": 132.8,
  "error_rate": 0.0,
  "baseline_latency_ms": 110.0,
  "latency_spike_pct": 20.7,
  "status": "healthy",
  "last_evaluated_utc": "2026-08-16T08:47:00Z"
}
```

#### `RollbackResult`
```json
{
  "success": true,
  "from_version": "v3",
  "to_version": "v2",
  "reason": "Canary latency spike 64.2% exceeded threshold 50.0%",
  "condition": "LATENCY_SPIKE",
  "timestamp_utc": "2026-08-16T08:48:00Z",
  "metadata": {}
}
```
