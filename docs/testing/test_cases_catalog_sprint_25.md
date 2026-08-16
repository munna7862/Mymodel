# Sprint 25: Pre-Development Test Cases Catalog

## Document Metadata
- **Sprint:** Sprint 25 (Live Ollama Hot-Reloading, Direct Preference Optimization (DPO) & Automated Canary Rollback)
- **Phase:** Phase 17 (Zero-Downtime Ollama Hot-Reloading, DPO Alignment & Automated Canary Rollback)
- **Author:** SDET Architect
- **Status:** APPROVED & LOCKED FOR IMPLEMENTATION

---

## 1. Test Architecture & Scope

This catalog specifies the test cases, validation contracts, and quality gates for Sprint 25 deliverables:
1. `src/nova/training/hot_reloader.py`:
   - `OllamaHotReloader` managing Modelfile generation with adapter paths, system prompts, parameters, and base models.
   - Asynchronous HTTP interaction with local Ollama daemon (`POST /api/create`, `POST /api/generate`).
   - Warm-up test probe execution measuring initial latency and response sanity before tag promotion.
   - Atomic hot-swapping of active champion tag (`nova-champion:latest`) in `NovaOrchestrator` and `ModelProvider`.
2. `src/nova/training/dpo_dataset.py` & `src/nova/training/models.py`:
   - `DPOPreferencePairGenerator` mining negative responses from `ErrorJournal` and pairing them with human-verified corrections or self-reflection critiques.
   - Structured JSON/JSONL dataset generation conforming to `{"prompt": "...", "chosen": "...", "rejected": "..."}`.
   - Pair quality validation, token length balance checks, duplicate filtering, and safety/toxicity scrubbing.
3. `src/nova/training/dpo_trainer.py`:
   - `DPOTrainer` executing Direct Preference Optimization on 4-bit quantized base models (NF4 QLoRA) within < 4.0 GB VRAM guardrails.
   - Bradley-Terry loss computation with adjustable temperature ($\beta$), reference model log-probabilities, and implicit reward margin calculation.
   - Resource governor bounds, thermal checks, memory safety monitoring, and adapter artifact export.
4. `src/nova/training/canary_monitor.py`:
   - `CanaryProbeMonitor` running continuous or periodic shadow probes against active champion models.
   - Telemetry collection: Time-to-First-Token (TTFT), tokens per second, perplexity/loss score, error rate.
   - Automated rollback trigger logic: detecting $>50\%$ latency regressions or high failure rates.
   - Automated rollback orchestration with `ModelRegistry` and `OllamaHotReloader`, and WebSocket alert broadcasting.
5. CLI & Integration Workflows:
   - CLI commands `nova training dpo`, `nova model hot-reload`, and `nova model canary`.
   - Full end-to-end integration pipeline from pair mining $\rightarrow$ DPO training $\rightarrow$ hot-reloading $\rightarrow$ canary probe telemetry $\rightarrow$ automated rollback.

---

## 2. Test Cases Specification

### Suite 25.1: Zero-Downtime Ollama Model Hot-Reloader (`test_hot_reloader.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-25.1.01` | Positive | Generate valid Modelfile content with FROM, ADAPTER, SYSTEM, and PARAMETER instructions. | Produces properly formatted Modelfile string pointing to champion base model and LoRA adapter weights. |
| `TC-25.1.02` | Positive | Asynchronously trigger Ollama `POST /api/create` stream and parse build status chunks. | Successfully streams create events and confirms model tag `nova-champion:latest` creation. |
| `TC-25.1.03` | Positive | Execute warm-up test probe on newly created champion model. | Sends test prompt, measures TTFT, verifies valid non-empty output below latency threshold. |
| `TC-25.1.04` | Positive | Atomic model pointer update in `NovaOrchestrator` and `ModelProvider`. | In-flight requests continue seamlessly; subsequent requests route to the new model tag without restart. |
| `TC-25.1.05` | Negative | Handle Ollama daemon connection error / offline endpoint gracefully. | Returns structured `HotReloadResult(success=False, error=...)` without crashing or corrupting active orchestrator state. |
| `TC-25.1.06` | Negative | Handle failed warm-up probe (timeout or malformed output). | Rejects hot-reload, preserves existing active champion, and logs failure telemetry. |
| `TC-25.1.07` | Boundary | Hot-reload with missing adapter file path or invalid template parameter. | Pre-flight validation catches missing file before dispatching to Ollama API. |

---

### Suite 25.2: DPO Dataset Generator & Preference Pair Miner (`test_dpo_dataset.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-25.2.01` | Positive | Mine preference pairs from `ErrorJournal` entries with reflections and corrected outputs. | Extracts valid `DPOPreferencePair` objects with prompt, chosen, and rejected strings. |
| `TC-25.2.02` | Positive | Validate pair token length balance ratio ($|\text{chosen}| / |\text{rejected}|$). | Identifies and flags or adjusts pairs exceeding extreme length skew thresholds. |
| `TC-25.2.03` | Positive | Export validated pairs to standard JSON / JSONL format for Hugging Face TRL / DPO consumption. | Serializes dataset with correct schema and validates JSON parsing integrity. |
| `TC-25.2.04` | Positive | Safety & prompt-injection scrubbing on mined preference pairs. | Sanitizes dangerous injection markers or toxic strings from training prompt/response pairs. |
| `TC-25.2.05` | Negative | Handle empty error journal or journal entries lacking corrected outputs. | Returns empty dataset gracefully with informational diagnostic logs. |
| `TC-25.2.06` | Boundary | Preference pair where chosen equals rejected text. | Filters out identical pairs during validation step. |

---

### Suite 25.3: 4-bit DPO Fine-Tuning Pipeline (`test_dpo_trainer.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-25.3.01` | Positive | Initialize `DPOTrainer` with 4-bit quantization config (NF4, double quant, bfloat16/fp16 compute). | Configures Peft/TRL-compatible parameters respecting < 4.0 GB VRAM guardrails. |
| `TC-25.3.02` | Positive | Compute DPO Bradley-Terry loss and implicit reward margins across chosen and rejected log-probs. | Loss decreases as chosen probability margin increases over rejected probability; returns accurate reward margins. |
| `TC-25.3.03` | Positive | Mock training loop step execution with gradient accumulation and learning rate scheduler. | Runs optimization steps, updates weights, and tracks metrics (loss, chosen_rewards, rejected_rewards, margin, kl). |
| `TC-25.3.04` | Positive | Export trained LoRA adapter weights and training summary metadata. | Saves adapter artifacts and metadata JSON to target artifact directory. |
| `TC-25.3.05` | Negative | VRAM budget exceeded during training step simulation. | Resource governor intercepts, triggers gradient checkpointing / micro-batch reduction, or raises controlled `ResourceExceededError`. |
| `TC-25.3.06` | Boundary | DPO training with single preference pair or small batch size. | Executes cleanly without zero-division or dimension mismatch errors. |

---

### Suite 25.4: Live Canary Probe Telemetry & Automated Rollback (`test_canary_monitor.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-25.4.01` | Positive | Execute shadow probe against active model and record `CanaryMetrics` (TTFT, tokens/sec, latency). | Records timestamped telemetry metrics in rolling buffer. |
| `TC-25.4.02` | Positive | Detect latency spike exceeding 50% baseline threshold and trigger rollback condition. | Anomaly detector flags regression and emits `RollbackTriggerCondition.LATENCY_SPIKE`. |
| `TC-25.4.03` | Positive | Detect high error rate exceeding error threshold and trigger rollback condition. | Anomaly detector flags regression and emits `RollbackTriggerCondition.ERROR_RATE_EXCEEDED`. |
| `TC-25.4.04` | Positive | Automated rollback execution: revert `ModelRegistry` active champion and hot-reload previous stable tag. | Restores previous champion tag in registry and triggers `OllamaHotReloader` to revert runtime pointer. |
| `TC-25.4.05` | Positive | Broadcast rollback alerts over WebSocket event bus / notification channel. | Emits structured JSON event with rollback reason, previous model, and current metrics. |
| `TC-25.4.06` | Negative | Shadow probe timeout or partial connection drop during canary window. | Increments probe error count without crashing background monitoring loop. |
| `TC-25.4.07` | Boundary | Canary evaluation with insufficient probe sample size (< minimum samples). | Defers rollback evaluation until minimum sample threshold is satisfied. |

---

### Suite 25.5: CLI & End-to-End Integration Pipeline (`test_cli_training_dpo.py`, `test_dpo_and_hot_reloading_pipeline.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-25.5.01` | Positive | CLI command `nova training dpo --help` and `nova training dpo run`. | Displays help flags and executes DPO training pipeline from CLI. |
| `TC-25.5.02` | Positive | CLI command `nova model hot-reload --model-tag <tag>`. | Invokes `OllamaHotReloader` to hot-swap active model tag via CLI. |
| `TC-25.5.03` | Positive | CLI command `nova model canary status` and `nova model canary probe`. | Inspects active canary telemetry and initiates on-demand probe. |
| `TC-25.5.04` | Positive | End-to-end pipeline: Mine pairs $\rightarrow$ Train DPO adapter $\rightarrow$ Hot-reload into Ollama $\rightarrow$ Canary monitor detects degradation $\rightarrow$ Automated rollback restores previous model. | Full closed-loop validation operates smoothly with zero manual intervention. |

---

## 3. SDET Quality Gate Acceptance Criteria

For Sprint 25 code to pass the SDET Quality Gate:
1. All unit and integration test scripts must strictly follow the AAA (Arrange-Act-Assert) pattern.
2. 100% of tests must pass offline with hermetic mocks for external Ollama HTTP servers and CUDA devices.
3. Zero flakiness or non-deterministic timeouts allowed.
4. Total test suite must execute cleanly with zero failures and zero regressions.
