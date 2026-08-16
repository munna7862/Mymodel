# Sprint 25: Live Ollama Hot-Reloading, Direct Preference Optimization (DPO) & Automated Canary Rollback

## Sprint Metadata
- **Phase:** Phase 17 (Zero-Downtime Ollama Hot-Reloading, DPO Alignment & Automated Canary Rollback)
- **Sprint Goal:** Enable zero-downtime model hot-swapping into the active Ollama runtime upon candidate promotion, implement Direct Preference Optimization (DPO) alignment from human feedback/error journals, and establish real-time canary latency/loss telemetry with automated rollback triggers.

---

## User Stories & Acceptance Criteria

### Story 25.1: Zero-Downtime Ollama Model Hot-Reloader
- **Description:** Implement an automated hot-reloading mechanism that bridges promoted champion adapters directly into the live Ollama daemon without server downtime.
- **Acceptance Criteria:**
  - `OllamaHotReloader` connects to the local Ollama API (`POST /api/create`) using newly generated Modelfiles.
  - Automatically loads the new champion tag (`nova-champion:latest`) and verifies warm-up latency with a test probe.
  - Seamlessly updates `NovaOrchestrator` and `ModelProvider` active model pointers without terminating client sessions or running missions.

### Story 25.2: DPO Dataset Generator & Preference Pair Miner
- **Description:** Mine preference pairs (`chosen` vs `rejected`) from user corrections, error journal reflections, and self-criticism loops for DPO training.
- **Acceptance Criteria:**
  - `DPOPreferencePairGenerator` extracts rejected responses from `ErrorJournal` and matches them with verified, corrected responses.
  - Generates structured DPO training datasets in standard JSON format (`{"prompt": "...", "chosen": "...", "rejected": "..."}`).
  - Validates formatting, length balance, and safety scrubbing on both branches.

### Story 25.3: 4-bit DPO Fine-Tuning Pipeline
- **Description:** Implement resource-governed Direct Preference Optimization fine-tuning within RTX 3050 hardware guardrails (< 4.0 GB VRAM).
- **Acceptance Criteria:**
  - `DPOTrainer` trains candidate LoRA adapters on preference pairs using Hugging Face TRL / PEFT with 4-bit NF4 base models.
  - Dynamic gradient accumulation and micro-batch size bounds preventing CUDA OOM.
  - Tracks implicit reward margin, loss curves, and policy KL divergence metrics.

### Story 25.4: Live Canary Probe Telemetry & Automated Rollback Engine
- **Description:** Continuously monitor live inference latency and output perplexity on the newly deployed champion model, triggering instant rollback if degradation occurs.
- **Acceptance Criteria:**
  - `CanaryProbeMonitor` executes periodic shadow probes on active models, measuring TTFT, throughput, and error rates.
  - If latency spikes $> 50\%$ or benchmark regression is detected on live probes, triggers `ModelRegistry.rollback_champion()` immediately.
  - Hot-reloads the previous stable champion in Ollama and dispatches alert notifications over WebSockets.

---

## Definition of Done (DoD)
- [ ] Pre-Development Test Cases Catalog committed to `docs/testing/test_cases_catalog_sprint_25.md`.
- [ ] Production implementation adhering to `dev-coding-standards` and strict type safety.
- [ ] Security audit verifying model creation permissions and sanitization of preference datasets.
- [ ] 100% green test pass rate on unit and integration test suites without regressions.
- [ ] Quadruple-review sign-offs completed (SDET, Dev Architect, Security Officer, Product Owner).
- [ ] Documentation, API contracts, and PR artifact committed.
