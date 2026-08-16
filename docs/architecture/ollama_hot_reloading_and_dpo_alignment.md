# Architecture: Zero-Downtime Ollama Hot-Reloading, DPO Alignment & Automated Canary Rollback

## 1. Overview & System Topology

Sprint 25 establishes closed-loop continuous model improvement and zero-downtime runtime governance for Project NOVA:
1. **DPO Alignment (`DPOPreferencePairGenerator`, `DPOTrainer`):** Continuous extraction of negative error experiences from `ErrorJournal` paired with validated corrections to compute Bradley-Terry preference optimization directly on 4-bit NF4 quantized models under strict VRAM guardrails (< 4.0 GB VRAM).
2. **Zero-Downtime Hot-Reloader (`OllamaHotReloader`):** Automated Modelfile generation and asynchronous hot-loading into the local Ollama daemon (`POST /api/create`) with warm-up latency verification before atomically updating live orchestrator and model provider pointers.
3. **Live Canary Telemetry & Rollback (`CanaryProbeMonitor`):** Real-time background shadow probing capturing TTFT, token throughput, and latency spikes. An automated anomaly trigger invokes `ModelRegistry.rollback_champion()` and hot-swaps back to the previous stable champion if a $>50\%$ latency regression or high error rate occurs.

---

## 2. Architecture & Data Flow

```mermaid
graph TD
    EJ[ErrorJournal & User Corrections] -->|Mine Pairs| DPG[DPOPreferencePairGenerator]
    DPG -->|Scrubbed JSONL| DT[DPOTrainer 4-bit NF4]
    DT -->|LoRA Adapter Weights| MR[ModelRegistry / PromotionEngine]
    MR -->|Promoted Champion| OHR[OllamaHotReloader]
    OHR -->|POST /api/create| OLLAMA[Local Ollama Daemon]
    OHR -->|Warm-Up Probe Passed| ORCH[NovaOrchestrator & ModelProvider]
    ORCH -->|Live Traffic| USER[User / Missions]
    CPM[CanaryProbeMonitor] -->|Shadow Probes| OLLAMA
    CPM -->|Latency Spike > 50% or Errors| RB[Automated Rollback Trigger]
    RB -->|Revert Pointer| MR
    RB -->|Hot-Reload Previous Champion| OHR
```

---

## 3. Layer Isolation & Safety Guarantees

- **Hermetic Isolation:** All components support client and registry injection, ensuring fast, deterministic offline unit and integration tests.
- **Strict Pydantic Boundaries:** Zero untyped dictionaries at runtime boundaries.
- **Hardware Bound:** Micro-batch sizing, gradient accumulation, and bfloat16/4-bit quantization keep training strictly within < 4.0 GB VRAM on NVIDIA RTX GPUs.
