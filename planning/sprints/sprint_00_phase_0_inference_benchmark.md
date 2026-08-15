# Sprint 00: Environment Verification & Dolphin 3B Local Inference Benchmark

## Sprint Metadata
* **Phase:** Phase 0 (Model & Local Inference)
* **Sprint Goal:** Verify local Python, CUDA, and Ollama environment, ingest `Dolphin3.0-Qwen2.5-3b` (GGUF Q4_K_M), and run an automated VRAM and token generation speed benchmark.
* **Target Hardware:** Lenovo LOQ, NVIDIA RTX 3050 6GB VRAM, 16GB RAM.

---

## User Stories & Acceptance Criteria

### Story 0.1: Environment & Hardware Discovery
* **As a** Developer,
* **I want to** run an automated diagnostic tool,
* **So that** I can verify Python 3.11+, PyTorch CUDA support, NVIDIA GPU status, and Ollama daemon connectivity.
* **Acceptance Criteria:**
  1. Diagnostic script detects NVIDIA RTX 3050 Laptop GPU.
  2. PyTorch confirms `torch.cuda.is_available() == True`.
  3. Ollama service is reachable on `http://127.0.0.1:11434`.

### Story 0.2: Model Ingestion & Health Check
* **As a** System,
* **I want to** pull and verify `Dolphin3.0-Qwen2.5-3b` via Ollama,
* **So that** the local foundation substrate is ready for inference.
* **Acceptance Criteria:**
  1. Automated script invokes `ollama list` and checks for `dolphin3.0-qwen2.5:3b` (or pulls it if missing).
  2. Test prompt generation completes successfully with non-empty response.

### Story 0.3: Telemetry & Performance Benchmarking
* **As an** Architect,
* **I want to** benchmark inference speed and memory footprint,
* **So that** I have a baseline for VRAM consumption and tokens/second.
* **Acceptance Criteria:**
  1. Benchmark measures Cold-Start Latency (ms), Time-To-First-Token (TTFT), and Generation Speed (tokens/sec).
  2. Peak GPU VRAM usage during generation is measured and verified to be $\le 3.5\text{ GB}$.
  3. Inference throughput meets the minimum bar of $\ge 25\text{ tokens/sec}$.

---

## Dev Deliverables & File Changes
* `scripts/verify_env.py`: Environment diagnostic tool.
* `scripts/benchmark_inference.py`: Automated VRAM & inference benchmarking script.
* `tests/unit/test_ollama_inference.py`: Pytest suite for model connectivity and parameter validation.

---

## SDET Test Matrix
* `test_cuda_available()`: Asserts PyTorch detects CUDA device.
* `test_ollama_daemon_running()`: Sends `GET /api/tags` to Ollama.
* `test_dolphin_inference_smoke()`: Sends structured prompt and asserts valid token completion.
* `test_vram_boundary_limit()`: Asserts peak VRAM during generation $< 3.5\text{ GB}$.

---

## Definition of Done (DoD)
- [ ] Diagnostic report generated and clean.
- [ ] Benchmark completed with real telemetry recorded.
- [ ] 100% green test suite.
- [ ] Dev Code Review & PO Acceptance Sign-off completed.
