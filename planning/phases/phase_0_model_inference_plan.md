# Phase 0 Plan: Local Model Inference & Hardware Telemetry

## 1. Executive Objective

Validate the local foundation model `Dolphin3.0-Qwen2.5-3b` on the Lenovo LOQ with NVIDIA RTX 3050 6 GB VRAM and 16 GB RAM using Ollama, with no paid cloud dependency.

This phase establishes the measured hardware baseline that every later phase must respect.

## 2. Model Source of Truth

Use the Ollama model:

`nchapman/dolphin3.0-qwen2.5:3b`

The current Ollama registry identifies this as a 3.09B Q4_K_M model of approximately 1.9 GB with a 32K model context. The underlying model is Dolphin3.0-Qwen2.5-3b.

Do not hard-code a third-party GGUF filename when the Ollama tag is available.

For later training, use the Hugging Face safetensors model separately. Do not train from GGUF.

## 3. Architecture & Constraints

```text
Windows
  │
  ├── NVIDIA Driver / CUDA
  │
  ├── Ollama local daemon
  │       └── Dolphin3.0-Qwen2.5:3b
  │
  └── NOVA benchmark / telemetry client
          ├── health
          ├── TTFT
          ├── generation throughput
          ├── VRAM
          ├── temperature
          └── RAM
```

Initial validation context:

- 2048 tokens baseline
- 4096 tokens secondary baseline
- 32K is the model capability, not the initial NOVA operating target

### Resource policy

Do not treat `3.5 GB VRAM` as an absolute model requirement. It is an initial target ceiling for the Ollama inference configuration.

Record:

- total VRAM;
- Ollama/model VRAM;
- other GPU consumers;
- peak VRAM;
- temperature;
- tokens/sec.

Later phases may establish separate inference and training envelopes.

## 4. Sprint 0A: Environment Verification

Implement automated inspection for:

- Python version;
- PyTorch version;
- CUDA availability;
- NVIDIA driver;
- GPU model;
- total VRAM;
- system RAM;
- Ollama executable;
- Ollama daemon;
- model availability.

Deliverable:

`reports/phase0/environment.json`

## 5. Sprint 0B: Model Ingestion

- Pull `nchapman/dolphin3.0-qwen2.5:3b`.
- Verify the model is available.
- Record model digest/identifier.
- Record model metadata.
- Run a deterministic smoke prompt.
- Confirm Ollama API connectivity.

Do not automatically download the Hugging Face training model in Phase 0.

## 6. Sprint 0C: Benchmark Harness

Measure at least:

- cold request latency;
- TTFT;
- generation throughput;
- prompt token count;
- generated token count;
- peak VRAM;
- peak GPU temperature;
- RAM usage;
- repeated-run variance.

Run multiple samples rather than accepting one measurement.

Store raw results as JSON and a human-readable Markdown report.

## 7. Sprint 0D: Test Suite

Create tests for:

- daemon connectivity;
- model availability;
- health endpoint;
- valid prompt completion;
- invalid request handling;
- benchmark schema;
- telemetry parsing.

Hardware-dependent tests must be marked separately so CI can run non-GPU tests without pretending to validate GPU behavior.

## 8. Acceptance Gate

Phase 0 passes when:

- [ ] RTX 3050 is detected.
- [ ] Ollama responds locally.
- [ ] Dolphin 3B loads successfully.
- [ ] 2048-token baseline is stable.
- [ ] 4096-token baseline is attempted and documented.
- [ ] TTFT and throughput are measured over repeated runs.
- [ ] Peak VRAM is recorded.
- [ ] Temperature and RAM telemetry are recorded.
- [ ] 100% of Phase 0 automated tests pass.
- [ ] A reproducible benchmark report exists.

### Important

Do not require an arbitrary `>=25 tokens/sec` gate before measuring the machine. Throughput depends on prompt length, generation length, quantization, thermal state and Ollama configuration. Establish a baseline first, then use that baseline as the regression target.

## 9. Exit Artifacts

```text
reports/
  phase0_environment.json
  phase0_benchmark.json
  phase0_benchmark.md

tests/
  phase0/
```

Only after this gate is green may Phase 1 begin.
