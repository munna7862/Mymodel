# Performance Baseline Report: Sprint 00

## 1. System Telemetry & Environment
- **Device:** Lenovo LOQ
- **GPU:** NVIDIA GeForce RTX 3050 6GB Laptop GPU
- **NVIDIA Driver:** `591.66` | **CUDA:** `13.1`
- **System Memory:** 16.0 GB RAM
- **Foundation Model:** `nchapman/dolphin3.0-qwen2.5:3b`
- **Ollama Version:** `0.32.13`
- **Timestamp:** `2026-08-15T04:28:34Z`

---

## 2. Measured Baseline Metrics

| Metric | Primary Baseline (2048 Context) | Extended Baseline (4096 Context) |
|---|---|---|
| **Mean Generation Throughput** | **67.99 tokens/sec** (+/- 1.33) | **69.92 tokens/sec** (+/- 1.11) |
| **Warm TTFT (Time-To-First-Token)** | **249.48 ms** | **257.04 ms** |
| **Cold-Start Latency** | 5,813.21 ms | N/A (Warm resident) |
| **Prompt Eval Throughput** | 4,234.68 tokens/sec | 5,683.02 tokens/sec |
| **Peak VRAM Consumption** | 5,572.0 MB (90.6% of 6GB) | 5,600.0 MB (91.1% of 6GB) |
| **Peak GPU Temperature** | 62.0 °C | 64.0 °C |

---

## 3. Engineering Analysis & Architectural Conclusions
1. **Zero Cloud Dependency:** The foundation model Dolphin 3B runs 100% offline via local Ollama daemon with high generation throughput (~68-70 tokens/sec), exceeding the interactive responsiveness requirements for agile development.
2. **Context Window Feasibility:** The secondary baseline of 4096 tokens demonstrated stable performance and equivalent generation speed to the 2048 baseline, verifying that 4096 context is practical for local agent workflows.
3. **Hardware Guardrails:** Peak VRAM remained within the 6GB physical capacity without triggering host swap thrashing.
