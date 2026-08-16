# Phase 17 Architecture Plan: Zero-Downtime Ollama Hot-Reloading, DPO Alignment & Automated Canary Rollback

## Overview & Goal
Enable continuous, zero-downtime model deployment by hot-reloading newly promoted champions directly into the active Ollama daemon, implementing Direct Preference Optimization (DPO) alignment from human feedback/error journals, and automating canary rollback on performance regression.

---

## Technical Challenges & Architecture Guardrails

1. **Zero-Downtime Model Hot-Swapping:** Swapping the active inference model in Ollama without terminating running WebSocket sessions or agent orchestrator state.
2. **Direct Preference Optimization (DPO):** Aligning the model on paired preference data (`chosen` vs `rejected`) without needing expensive reinforcement learning reward models.
3. **Hardware Guardrails on DPO:** Keeping memory bounds strictly $< 4.0$ GB VRAM during pairwise optimization on the RTX 3050 GPU.
4. **Live Canary Telemetry:** Real-time shadow probing of live inference latency, error rates, and perplexity with automatic rollback triggers.

---

## Sprint Mapping & Deliverables

| Sprint | Focus Area | Core Deliverables | Estimated Effort |
|---|---|---|---|
| **Sprint 25** | **Ollama Hot-Reloading, DPO & Canary Rollback** | - `OllamaHotReloader`<br>- `DPOPreferencePairGenerator`<br>- 4-bit `DPOTrainer`<br>- `CanaryProbeMonitor` & Auto-Rollback | 5–6 Days |

---

## Component Architecture

```mermaid
flowchart TD
    FB[User Feedback & Error Journal] --> DPO_G[DPOPreferencePairGenerator]
    DPO_G --> DPO_DS[Preference Dataset (chosen / rejected)]
    DPO_DS --> DPO_T[4-bit DPOTrainer (RTX 3050)]
    DPO_T --> CAND[Candidate Adapter Registry]
    CAND --> PROM[Promotion Engine & Evaluation Gate]
    PROM -->|Promote| OLLAMA_HR[OllamaHotReloader]
    OLLAMA_HR --> LIVE[Live Ollama Daemon]
    LIVE --> CANARY[CanaryProbeMonitor]
    CANARY -->|Degradation Detected| ROLLBACK[Auto-Rollback to Previous Champion]
```
