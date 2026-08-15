# Phase 0 Plan: Local Model Inference & Hardware Telemetry

## 1. Executive Objective
Validate and benchmark the local foundation model `Dolphin3.0-Qwen2.5-3b` running entirely on local hardware (Lenovo LOQ - NVIDIA RTX 3050 6GB VRAM, 16GB RAM) via Ollama with zero paid cloud APIs.

---

## 2. Technical Architecture & Constraints
* **Inference Engine:** Ollama local daemon (`http://127.0.0.1:11434`) running GGUF Q4_K_M (~2.0 GB).
* **Target Model:** `nchapman/dolphin3.0-qwen2.5:3b` (or official quantized tag).
* **VRAM Ceiling:** Hard maximum of 3.5 GB allocated to inference to preserve VRAM for background tasks.
* **Context Window:** 2048 – 4096 tokens max for initial validation.
* **Telemetry:** Real-time GPU VRAM, temperature, and generation speed (tokens/second) capture.

---

## 3. Scope & Deliverables
1. **Environment Verification:** Automated inspection of Python 3.11+, PyTorch CUDA availability, NVIDIA Driver / nvidia-smi, system RAM, and Ollama service.
2. **Model Ingestion:** Automated pull and verification of `Dolphin3.0-Qwen2.5-3b`.
3. **Inference Benchmarking:** Standalone benchmark script calculating:
   * Cold start latency (ms).
   * Time to First Token (TTFT).
   * Generation throughput (tokens/sec).
   * Peak VRAM consumption during generation.
4. **Automated Test Suite:** `pytest` suite testing Ollama connectivity, model health, prompt completion, and parameter validation.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] PyTorch detects CUDA GPU (`NVIDIA GeForce RTX 3050 Laptop GPU`).
- [ ] Ollama responds on `127.0.0.1:11434` with `dolphin3.0-qwen2.5:3b` loaded.
- [ ] Peak VRAM consumption is $\le 3.5\text{ GB}$.
- [ ] Inference speed is $\ge 25\text{ tokens/sec}$.
- [ ] 100% test pass rate on Phase 0 test suite.
- [ ] Telemetry and benchmark report documented in walkthrough.
