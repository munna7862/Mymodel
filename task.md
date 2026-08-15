# Sprint 00: Environment Verification & Dolphin 3B Local Inference Baseline

## Sprint Metadata
- **Phase:** Phase 0 (Model & Local Inference)
- **Sprint:** Sprint 00
- **Goal:** Verify the local runtime, identify the exact Ollama model (`nchapman/dolphin3.0-qwen2.5:3b`), and establish a measured, reproducible inference baseline for the Lenovo LOQ RTX 3050 6GB VRAM / 16GB RAM without paid cloud dependencies.
- **Active Branch:** `feature/sprint-00-inference-benchmark`
- **Current Persona:** Scrum Master $\rightarrow$ Handoff to SDET Architect

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-00-inference-benchmark`
- [x] Initialize central sprint tracker `task.md` with granular sub-tasks and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [ ] Draft `docs/testing/test_cases_catalog_sprint_00.md` covering:
  - Positive / Happy Paths: Hardware detection, Ollama health check, model ingestion/digest verification, deterministic prompt execution, repeated benchmark runs (2048 and 4096 tokens).
  - Negative / Failure Paths: Ollama daemon offline/unreachable, missing model, invalid context window lengths, malformed JSON response parsing.
  - Boundary / Edge Cases: Cold vs warm start delta, VRAM allocation limits (6GB ceiling), GPU temperature threshold checks, CI mode (CPU fallback / mock detection).
- [ ] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [ ] **Story 0.1: Environment & Hardware Discovery**
  - [ ] Implement `scripts/verify_env.py` to detect Python, PyTorch, CUDA, NVIDIA Driver / GPU model, total VRAM, system RAM, and Ollama daemon connectivity (`127.0.0.1:11434`).
  - [ ] Generate structured `reports/phase0_environment.json`.
- [ ] **Story 0.2: Model Ingestion & Health Check**
  - [ ] Implement model inspection and verification for `nchapman/dolphin3.0-qwen2.5:3b`.
  - [ ] Record model digest, parameter size, quantization format (Q4_K_M), and context window capabilities (32K capability).
  - [ ] Implement deterministic smoke prompt completion test.
- [ ] **Story 0.3: Reproducible Inference Benchmark**
  - [ ] Implement `scripts/benchmark_inference.py` to execute repeated benchmark runs.
  - [ ] Capture cold-start latency, Time-To-First-Token (TTFT), generation throughput (tokens/sec), prompt/generation token counts, peak VRAM usage, GPU temperature, and system RAM.
  - [ ] Execute primary 2048-token baseline and secondary 4096-token baseline.
  - [ ] Generate structured `reports/phase0_benchmark.json` and human-readable `reports/phase0_benchmark.md`.
- [ ] Perform **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards` (strict type hints, centralized error handling, resource cleanup).

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [ ] Perform OWASP security review and subprocess / shell injection vulnerability scan in benchmark/discovery scripts.
- [ ] Audit local network binding and endpoint security (`127.0.0.1:11434`).
- [ ] Validate prompt sanitization and secret safety (zero hard-coded credentials or unauthorized remote telemetry).
- [ ] Sign off on Security Audit Gate.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [ ] Implement automated test suite in `tests/phase0/`:
  - `tests/phase0/test_environment.py`: CUDA detection, system RAM, and environment telemetry.
  - `tests/phase0/test_ollama_client.py`: Ollama connectivity, model availability, health endpoints, deterministic prompt completion, error handling.
  - `tests/phase0/test_benchmark_telemetry.py`: Schema validation, metrics parsing (TTFT, throughput, VRAM, temperature), statistical run-to-run variance.
- [ ] Ensure clear separation between hermetic/CPU mock tests (CI-safe) and live GPU/Ollama integration tests (marked with `@pytest.mark.hardware`).
- [ ] Execute full test suite locally with `pytest` and achieve 100% green pass report.
- [ ] Conduct formal **Test Automation Quality Gate Review** and hand off to Product Owner.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [ ] Verify all User Stories 0.1, 0.2, and 0.3 against Definition of Done (DoD):
  - Exact Ollama model verified and documented.
  - 2048-token baseline measured; 4096-token baseline attempted and documented.
  - Peak VRAM, TTFT, temperature, and generation throughput recorded without hardcoded arbitrary thresholds.
  - `reports/phase0_environment.json`, `reports/phase0_benchmark.json`, and `reports/phase0_benchmark.md` generated and formatted.
  - 100% automated test suite pass rate verified.
- [ ] Authorize sprint release and hand off to DevOps Engineer.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [ ] Generate sprint PR description and documentation artifacts in `docs/pull_requests/`.
- [ ] Verify clean git status and commit hygiene with conventional commit messages.
- [ ] Push `feature/sprint-00-inference-benchmark` branch to remote origin.
- [ ] Submit GitHub Pull Request summary for human review and merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 00 kicked off; proceed with drafting Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_00.md`. | Assigned / Active |

---

## Definition of Done (DoD) Checklist
- [ ] Exact Ollama model `nchapman/dolphin3.0-qwen2.5:3b` verified with metadata & digest recorded.
- [ ] 2048-token operating baseline measured with cold-start, TTFT, throughput, peak VRAM, and temp.
- [ ] 4096-token secondary baseline attempted and documented.
- [ ] Peak VRAM, TTFT, and throughput recorded across repeated runs.
- [ ] Hardware environment report `reports/phase0_environment.json` generated.
- [ ] Benchmark reports `reports/phase0_benchmark.json` and `reports/phase0_benchmark.md` generated.
- [ ] 100% Phase 0 automated tests pass (`tests/phase0/`).
- [ ] Quadruple-review sign-offs complete (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [ ] Feature branch pushed to GitHub with PR artifact drafted.
