# Architecture Design — Sprint 13: 4-bit QLoRA Training Pipeline & Candidate Adapter Registry

## Document Metadata
- **Sprint:** Sprint 13 (Phase 8: QLoRA Fine-Tuning Pipeline)
- **Author:** Dev Architect & Senior SDE
- **Target Subsystem:** `src/nova/training/`

---

## 1. System Architecture & Critical Model Boundary

The fine-tuning architecture strictly bifurcates inference serving and training execution:

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                            SYSTEM MODEL BOUNDARY                             │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  [Production Inference Engine]                                              │
│  Ollama Daemon (127.0.0.1:11434) ──► GGUF Quantized Model                    │
│                                                                              │
│  [Fine-Tuning Training Pipeline]                                             │
│  Hugging Face Safetensors ──► 4-bit NF4 Quantization ──► PEFT QLoRA Adapter  │
│                                                                              │
│  * CRITICAL INVARIANT: Direct training from GGUF is strictly forbidden.      │
│                                                                              │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Hardware Guardrails & Memory Allocation Model (RTX 3050 6GB)

Fine-tuning is constrained to operate reliably within the hardware limits of an NVIDIA RTX 3050 Laptop GPU (6,144 MB VRAM, 75W TGP).

```mermaid
graph TD
    subgraph RTX_3050_6GB [RTX 3050 6GB VRAM Allocation Budget]
        Base["Base Dolphin 3B (4-bit NF4) ~1.75 GB"]
        Adapters["LoRA Weights (r=8) + 8-bit AdamW ~0.40 GB"]
        Activations["Activations (seq=1024, micro_batch=1, grad_ckpt=True) ~0.68 GB"]
        Workspace["CUDA Workspace & KV Buffer ~0.50 GB"]
        SafetyMargin["Safety Headroom Reserve ~2.81 GB"]
    end
```

### Hyperparameter Discipline:
- **Quantization:** 4-bit NormalFloat4 (`nf4`) with double quantization enabled.
- **Compute Dtype:** `bfloat16` (fallback `float16`).
- **LoRA Configuration:** Rank $r=8$, Scaling $\alpha=16$, Dropout $p=0.05$.
- **Target Modules:** `["q_proj", "k_proj", "v_proj", "o_proj"]`.
- **Gradient Accumulation:** Micro-batch size $1$, gradient accumulation steps $8$ (effective batch size $8$).
- **Max Sequence Length:** $1024$ tokens.
- **Hardware Circuit Breaker:** Pre-flight and per-step telemetry enforcing hard ceiling at $5.5\text{ GB}$.

---

## 3. Training Telemetry, Checkpointing & Lineage Tracking

```mermaid
sequenceDiagram
    autonumber
    participant Trainer as QLoRATrainer
    participant Guard as VRAM Guardrail
    participant Ckpt as Checkpoint Store
    participant Reg as Candidate Registry
    participant Champ as Champion Firewall

    Trainer->>Guard: Pre-flight VRAM estimation check
    Guard-->>Trainer: Approved (Est. ~3.33 GB < 5.50 GB)
    loop Every Training Step
        Trainer->>Trainer: Forward/Backward Pass + Telemetry Snapshot
        Trainer->>Guard: Verify VRAM <= 5.5 GB
        opt Step % save_steps == 0
            Trainer->>Ckpt: Save checkpoint-{step} (adapter weights, optimizer, lr)
        end
    end
    Trainer->>Trainer: Finalize training & compute manifest SHA-256
    Trainer->>Reg: Register candidate in models/candidates/<candidate_id>/
    Reg->>Champ: Enforce Champion Immutability Firewall (models/champion untouched)
    Reg-->>Trainer: Candidate Registered (REGISTERED status)
```

### Lineage Manifest (`training_run_manifest.json`):
Every training run produces a cryptographically sealed manifest recording:
- `run_id` & `candidate_id`
- Base model repository ID, revision, and git hash
- Dataset path, version, and SHA-256 checksum
- Step-level loss curve and learning rate progression
- Peak VRAM allocation and average step latency
- Host hardware, CUDA, PyTorch, and Python versions
- Checkpoint directory history and composite SHA-256 hash.

---

## 4. Candidate Adapter Registry & Champion Protection Firewall

All candidate adapters are isolated in `models/candidates/<candidate_id>/`.
The registry enforces:
1. **Absolute Champion Immutability:** `models/champion/` is strictly read-only during all training and registration phases. Any write targeting `models/champion/` immediately triggers `ChampionImmutabilityError`.
2. **Directory Traversal Protection:** Candidate IDs with traversal characters (`..`, `/`, `\`) are rejected with `SecurityViolationError`.
3. **Adapter Reload Lifecycle:** `load_candidate_adapter()` validates PEFT config and weight tensors, enabling evaluation harnesses to benchmark candidate adapters against baseline performance.
