# Architecture Specification: Autonomous Thought Engine & Structured Cycles

## 1. Executive Summary & Problem Formulation
Traditional recursive reasoning agents frequently suffer from **runaway computation**, infinite loops, hallucination drift, and factual state contamination when internal raw chain-of-thought traces leak into durable episodic memory or fine-tuning datasets.

The Nova **Autonomous Thought Engine** implements a **bounded, deterministic cognitive cycle** with strict circuit breakers, loop detection, and complete isolation between ephemeral scratchpad tokens and durable structured memory.

---

## 2. Structured Thought Cycle Flow

```mermaid
flowchart TD
    A([Seed Question / Unresolved Topic]) --> B[1. Memory Retrieval]
    B --> C[2. Hypothesis Formulation]
    C --> D{Loop Detection Check}
    D -- Loop Detected --> L([Early Exit: LOOP_DETECTED])
    D -- Novel State --> E[3. Rigorous Self-Critique]
    E --> F[4. Alternative Explanations]
    F --> G[5. Evidence Assessment & Confidence]
    G --> H{Convergence / Max Cycles?}
    H -- Conclusive or Limit Reached --> I[6. Structured Conclusion Synthesis]
    H -- Unresolved --> J[7. Next Focus Question]
    J --> B
    I --> K([Persist Structured Conclusion to Memory Store])
```

---

## 3. Circuit Breakers & Safety Guardrails

| Guardrail | Default Value | Mechanism | Failure Action |
|---|---|---|---|
| **Max Cycles** | `5` cycles | Iteration counter | Stops exploration, synthesizes best-effort conclusion (`MAX_CYCLES_EXCEEDED`). |
| **Token Budget** | `4000` tokens | Cumulative token accounting | Trips breaker immediately, returns partial conclusion (`TOKEN_BUDGET_EXCEEDED`). |
| **Wall-Clock Timeout** | `30.0`s | `asyncio.wait_for` timer | Aborts in-flight execution gracefully (`TIMEOUT`). |
| **Loop / Stagnation** | Window = `3` | Normalized token hash matching | Flags recursive duplicate state, exits (`LOOP_DETECTED`). |
| **Cancellation** | On-demand | `CancellationToken` / async signal | Releases locks, records partial trace (`CANCELLED`). |

---

## 4. Privacy & Chain-of-Thought Isolation
- **Ephemeral Scratchpad:** Step-by-step reasoning tokens reside in `ThoughtStepResult.raw_scratchpad` purely for ephemeral execution telemetry.
- **Durable Persistence:** Only `ThoughtConclusion` (`summary`, `confidence`, `evidence_refs`) and sanitized `ThoughtRecord` exports (`to_durable_dict()`) are committed to SQLite memory stores.
- **Zero Training Contamination:** Unverified raw thoughts are never indexed into durable semantic or episodic vectors.
