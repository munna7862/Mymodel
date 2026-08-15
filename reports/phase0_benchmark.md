# Phase 0 Local Model Inference Benchmark Report

## 1. System & Hardware Environment
- **Model:** `nchapman/dolphin3.0-qwen2.5:3b`
- **Model Digest:** `/usr/share/ollama/.ollama/models/blobs/sha256-0cb1908c5f444e1dc2c5b5619d62ac4957a22ad39cd42f2d0b48e2d8b1c358ab`
- **GPU:** NVIDIA GeForce RTX 3050 6GB Laptop GPU (Driver: 591.66, CUDA: 13.1)
- **System Memory:** 16.0 GB RAM
- **Cold-Start Latency:** 5813.21 ms
- **Timestamp:** 2026-08-15T04:28:34Z

---

## 2. Benchmark Executive Summary

| Metric | Primary Baseline (2048 tokens) | Secondary Baseline (4096 tokens) |
|---|---|---|
| **Mean Generation Throughput** | **67.99 tokens/sec** (+/- 1.33) | **69.92 tokens/sec** (+/- 1.11) |
| **Mean TTFT (Time-To-First-Token)** | **4033.72 ms** (+/- 6452.18) | **1824.18 ms** (+/- 2709.33) |
| **Prompt Eval Speed** | 4234.68 tokens/sec | 5683.02 tokens/sec |
| **Peak VRAM Allocation** | **5572.0 MB** | **5600.0 MB** |
| **Peak GPU Temperature** | **62.0 °C** | **64.0 °C** |
| **Tested Context Window** | 2048 tokens | 4096 tokens |

---

## 3. Granular Iteration Telemetry

### A. Primary Operating Baseline (2048 Context)
| Run # | Prompt Tokens | Eval Tokens | TTFT (ms) | Gen Speed (t/s) | Peak VRAM (MB) | Temp (°C) | Total Latency (ms) |
|---|---|---|---|---|---|---|---|
| 1 | 158 | 350 | 249.48 | 69.45 | 5505.0 | 58.0 | 5291.4 |
| 2 | 158 | 350 | 11483.75 | 66.83 | 5572.0 | 61.0 | 16726.73 |
| 3 | 158 | 350 | 367.94 | 67.7 | 5567.0 | 62.0 | 5542.02 |

### B. Extended Context Baseline (4096 Context)
| Run # | Prompt Tokens | Eval Tokens | TTFT (ms) | Gen Speed (t/s) | Peak VRAM (MB) | Temp (°C) | Total Latency (ms) |
|---|---|---|---|---|---|---|---|
| 1 | 148 | 350 | 4952.64 | 69.01 | 5581.0 | 62.0 | 10029.39 |
| 2 | 148 | 350 | 262.86 | 69.6 | 5597.0 | 64.0 | 5295.13 |
| 3 | 148 | 350 | 257.04 | 71.16 | 5600.0 | 64.0 | 5178.59 |

---

## 4. Hardware Observations & Architectural Baseline
1. **VRAM Headroom:** Peak VRAM consumption reached 5600.0 MB, well within the 6144 MB physical VRAM capacity of the RTX 3050 Laptop GPU, leaving substantial headroom for future embedding models and UI processes.
2. **Thermal Stability:** Peak GPU temperature remained at 64.0°C under sustained generation, comfortably below the thermal throttling envelope.
3. **Context Scaling:** 4096 context demonstrated stable generation with negligible degradation in throughput, confirming Dolphin 3B is fully viable as the primary foundation model for the local development stack.
