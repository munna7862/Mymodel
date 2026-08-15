# Sprint 00: Environment Verification & Dolphin 3B Local Inference Baseline

## Sprint Metadata
- **Phase:** Phase 0 (Model & Local Inference)
- **Sprint Goal:** Verify the local runtime, identify the exact Ollama model, and establish a measured inference baseline for the Lenovo LOQ RTX 3050 6GB / 16GB RAM.
- **Primary model:** `nchapman/dolphin3.0-qwen2.5:3b`
- **Inference runtime:** Ollama / GGUF

## User Stories & Acceptance Criteria

### Story 0.1: Environment & Hardware Discovery
- Detect Python, PyTorch, CUDA, NVIDIA driver/GPU, VRAM, RAM and Ollama.
- Confirm Ollama is reachable on `127.0.0.1:11434`.
- Produce `reports/phase0_environment.json`.

### Story 0.2: Model Ingestion & Health Check
- Verify or pull `nchapman/dolphin3.0-qwen2.5:3b`.
- Record model identifier/digest and metadata.
- Execute a deterministic smoke prompt.
- Do not download or train the Hugging Face training model in this sprint.

### Story 0.3: Reproducible Inference Benchmark
Measure repeated runs for:
- cold-start latency;
- TTFT;
- generation throughput;
- prompt/generated tokens;
- peak VRAM;
- GPU temperature;
- RAM;
- run-to-run variance.

Test 2048 tokens as the primary operating target and attempt 4096 as a secondary baseline.

**Important:** Do not hard-code `>=25 tokens/sec` or `<=3.5 GB` as universal acceptance criteria. Record the real machine baseline first. Later phases may enforce regression ceilings against measured results.

## Dev Deliverables
- `scripts/verify_env.py`
- `scripts/benchmark_inference.py`
- `reports/phase0_environment.json`
- `reports/phase0_benchmark.json`
- `reports/phase0_benchmark.md`
- `tests/phase0/`

## Test Matrix
- CUDA detection
- Ollama health
- model availability
- inference smoke
- telemetry parsing
- benchmark schema
- repeated-run consistency

Hardware tests must be separable from CPU-only CI tests.

## Definition of Done
- [ ] Exact Ollama model verified.
- [ ] 2048-token baseline measured.
- [ ] 4096-token baseline attempted and documented.
- [ ] Peak VRAM, TTFT and throughput recorded.
- [ ] Environment report generated.
- [ ] 100% Phase 0 automated tests pass.
- [ ] PO/dev sign-off completed.
