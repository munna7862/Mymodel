# API Contracts & Data Specifications — Sprint 11: Sequential Cognitive Roles

## Document Metadata
- **Sprint:** Sprint 11 (Phase 6: Multi-Agent Cognitive Roles)
- **Status:** APPROVED / IMPLEMENTED
- **Deliverables:** `src/nova/agents/`

---

## 1. Domain Overview & Cognitive Pipeline Architecture
Sprint 11 introduces a sequential multi-agent cognitive architecture where four distinct reasoning personas (**Researcher**, **Critic**, **Simulator**, and **Verifier**) execute sequentially on a **single local model provider**.

```mermaid
flowchart LR
    A[Seed Claim / Inquiry] --> B[Researcher Role]
    B -->|CognitiveHandoff| C[Critic Role]
    C -->|CognitiveHandoff| D[Simulator Role]
    D -->|CognitiveHandoff| E[Verifier Role]
    E --> F[PipelineExecutionResult]

    subgraph Single Model Lock & Telemetry Guardrail
        B
        C
        D
        E
    end
```

---

## 2. Core Data Models & Schemas

### A. `CognitiveHandoff`
Structured compact transfer object passed sequentially between roles. Context is bounded ($O(1)$ transfer) without raw transcript accumulation.

```json
{
  "handoff_id": "550e8400-e29b-41d4-a716-446655440000",
  "claim_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "claim": "Water boils at 100°C under standard 1 atm atmospheric pressure.",
  "current_stage": "critic",
  "research": {
    "claim": "Water boils at 100°C under standard 1 atm atmospheric pressure.",
    "sub_questions": ["What is the boiling point at 1 atm?", "How does elevation affect this?"],
    "evidence_items": [
      {
        "evidence_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
        "content": "Empirical thermodynamic measurements confirm standard boiling point of pure water at 101.325 kPa is 99.97°C (approx 100°C).",
        "source": "thermodynamics_handbook",
        "confidence": 0.99,
        "relevance_score": 1.0,
        "metadata": {}
      }
    ],
    "unresolved_questions": [],
    "confidence": 0.95,
    "summary": "Verified via standard empirical thermodynamic reference.",
    "raw_token_count": 185
  },
  "critic": null,
  "simulation": null,
  "verification": null,
  "evidence_refs": ["thermodynamics_handbook: Empirical thermodynamic measurements confirm standard boiling..."],
  "critic_notes": [],
  "alternatives": [],
  "simulation_results": [],
  "confidence": 0.95,
  "compact_summary": "Verified via standard empirical thermodynamic reference.",
  "stage_history": ["researcher"],
  "created_at": "2026-08-15T09:00:00Z",
  "updated_at": "2026-08-15T09:00:01Z"
}
```

### B. `PipelineExecutionResult`
Final synthesized result returned by `SequentialCognitiveCoordinator.run()`.

```json
{
  "handoff_id": "550e8400-e29b-41d4-a716-446655440000",
  "claim": "Water boils at 100°C under standard 1 atm atmospheric pressure.",
  "final_state": "VERIFIED",
  "final_confidence": 0.92,
  "handoff": { "...": "..." },
  "telemetry": {
    "stage_timings_ms": {
      "researcher": 120.5,
      "critic": 115.2,
      "simulator": 130.8,
      "verifier": 105.4
    },
    "token_usage": {
      "researcher": 185,
      "critic": 160,
      "simulator": 210,
      "verifier": 140
    },
    "total_tokens": 695,
    "total_duration_ms": 475.0,
    "gpu_vram_peak_mb": 0.0,
    "gpu_utilization_pct": 0.0,
    "single_model_lock_verified": true
  },
  "success": true,
  "error": null
}
```

---

## 3. Epistemic Verification States & Anti-Consensus Firewall
The Verifier role enforces strict epistemic gating:

| Scenario | Evidence Available? | Critic Vulnerability | Resulting Verification State |
| :--- | :--- | :--- | :--- |
| Empirical Corroboration | Yes ($\ge 1$ ref) | Low ($\le 0.3$) | `VERIFIED` |
| Moderate Uncertainty | Yes | Moderate ($0.31 - 0.69$) | `PROBABLE` |
| Speculative Consensus | **No** (0 refs) | Low / High | **`HYPOTHESIS`** *(Anti-Consensus Firewall)* |
| Critical Refutation | Irrelevant | High ($\ge 0.7$) | `CONTRADICTED` |
