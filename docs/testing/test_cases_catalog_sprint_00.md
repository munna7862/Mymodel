# Test Cases Catalog: Sprint 00 (Phase 0 Inference Benchmark)

## 1. Overview & Objectives
This catalog establishes the pre-development testing matrix and verification requirements for **Sprint 00: Environment Verification & Dolphin 3B Local Inference Baseline**.

The suite ensures zero-regression, deterministic error handling, and robust telemetry capture across local hardware (Lenovo LOQ RTX 3050 6GB VRAM / 16GB RAM) and the Ollama runtime with `nchapman/dolphin3.0-qwen2.5:3b`.

---

## 2. Test Cases Matrix

### A. Environment Discovery (`scripts/verify_env.py`)

| Test ID | Category | Scenario / Input | Expected Result / Assertion |
|---|---|---|---|
| `TC-ENV-001` | **Positive** | Standard execution with NVIDIA GPU present | Returns exit code 0, identifies Python >=3.10, PyTorch, CUDA version, NVIDIA GPU name (`RTX 3050 Laptop GPU`), VRAM >= 5.5 GB, System RAM >= 14 GB. Emits valid JSON to `reports/phase0_environment.json`. |
| `TC-ENV-002` | **Positive** | Ollama daemon active on `127.0.0.1:11434` | Successfully connects to `/api/version` and `/api/tags`, reporting `ollama_reachable: true` and listing installed models. |
| `TC-ENV-003` | **Negative** | Ollama daemon offline or port blocked | Gracefully reports `ollama_reachable: false` with clear diagnostics; does not crash with raw unhandled `ConnectionRefusedError`. Exits with structured status. |
| `TC-ENV-004` | **Boundary** | CI / Non-GPU execution environment (No CUDA / CPU-only) | Detects `cuda_available: false`, logs warning, captures CPU and System RAM telemetry without throwing runtime exceptions. |
| `TC-ENV-005` | **Boundary** | JSON Schema compliance | Output JSON strictly conforms to expected environment schema with non-null fields for platform, python_version, ram_total_gb, and vram_total_gb. |

---

### B. Model Ingestion & Health Smoke Check (`scripts/verify_env.py` / `scripts/benchmark_inference.py`)

| Test ID | Category | Scenario / Input | Expected Result / Assertion |
|---|---|---|---|
| `TC-MDL-001` | **Positive** | Model `nchapman/dolphin3.0-qwen2.5:3b` present in Ollama | Model is detected via `/api/tags` or `/api/show`; digest, parameter count (~3.09B), and quantization (`Q4_K_M`) recorded. |
| `TC-MDL-002` | **Positive** | Deterministic smoke prompt execution ("Respond with exactly 'PONG'") | Model generates expected output within reasonable latency (< 5.0s cold start), TTFT measured, response non-empty. |
| `TC-MDL-003` | **Negative** | Model missing from local registry | Scripts return explicit error payload directing user to pull `nchapman/dolphin3.0-qwen2.5:3b` without crashing unhandled. |
| `TC-MDL-004` | **Negative** | Malformed / empty prompt string | API wrapper rejects empty prompt or handles gracefully with status `400 / Bad Request`. |

---

### C. Inference Benchmark & Telemetry (`scripts/benchmark_inference.py`)

| Test ID | Category | Scenario / Input | Expected Result / Assertion |
|---|---|---|---|
| `TC-BNCH-001` | **Positive** | 2048-token context baseline run (repeated 3 iterations) | Measures cold-start latency, warm TTFT, generation throughput (tokens/sec), prompt/eval token counts, peak VRAM (MB), GPU temperature (°C), and system RAM (GB). Calculates mean and standard deviation. |
| `TC-BNCH-002` | **Positive** | 4096-token secondary context baseline attempt | Successfully measures or records maximum attainable context, capturing memory overhead and throughput under extended context. |
| `TC-BNCH-003` | **Negative** | Premature inference cancellation / timeout | Client enforces timeout guardrail (e.g. 120s max), cleans up GPU stream, and returns partial telemetry with failure status. |
| `TC-BNCH-004` | **Boundary** | VRAM Ceiling Safety Guardrail | Monitors peak VRAM; logs alert if allocation exceeds 5.2 GB (>85% of 6GB physical capacity) to prevent OOM driver resets. |
| `TC-BNCH-005` | **Boundary** | Thermal Guardrail | Telemetry records GPU temperature; issues warning if temperature exceeds 80°C. |
| `TC-BNCH-006` | **Boundary** | Telemetry Parsing & Schema Integrity | Generates both `reports/phase0_benchmark.json` and `reports/phase0_benchmark.md` adhering to schema with zero NaN or undefined values. |

---

## 3. Test Automation Strategy & Quality Gates
1. **Hermetic Unit Tests:** Offline unit tests located in `tests/phase0/` with mocked HTTP responses (`httpx` / `unittest.mock`) to validate parsing logic, schema integrity, and error fallbacks without requiring GPU.
2. **Hardware Integration Tests:** Live integration tests marked with `@pytest.mark.hardware` requiring active Ollama daemon and GPU.
3. **Execution Gate:** 100% green pass on `pytest -v tests/phase0` before release sign-off.
