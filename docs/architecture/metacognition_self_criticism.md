# Architecture: Metacognition, Self-Criticism & Refinement

## System Context & Design Intent
The metacognition subsystem in Project NOVA provides epistemic governance for thought candidate generation. When an agent forms hypotheses or synthesizes complex conclusions, raw generation is susceptible to:
1. **Sweeping Unsupported Assumptions:** Generalizations without empirical proof.
2. **Circular Reasoning (Tautologies):** Propositions whose premises assume the conclusion.
3. **Simulation Leakage:** Hypothetical scenarios treated as factual truth in durable memory.
4. **Contradictions & Counterargument Blindspots:** Unaccounted counter-evidence.
5. **Invented Verification:** Fabricating citations or artificially marking unverified evidence as true.

To eliminate these vulnerabilities, Sprint 08 delivers a decoupled, budget-bounded **Self-Critic Auditor** and **Structured Refinement Pipeline**.

```mermaid
flowchart TD
    subgraph Refinement Pipeline [5-Stage Deterministic Flow]
        D[1. DRAFT] --> C[2. CRITIC]
        C -->|Flaws / Low Confidence| A[3. ALTERNATIVES]
        C -->|Clean & High Confidence| E[4. EVIDENCE CHECK]
        A --> E
        E --> F[5. FINAL]
    end

    subgraph Self-Critic Auditor [Epistemic Audit Gates]
        C -.-> A1[Assumptions Auditor]
        C -.-> A2[Evidence Strength Scorer]
        C -.-> A3[Circularity Detector]
        C -.-> A4[Contradiction Detector]
        C -.-> A5[Simulation Boundary Guard]
        C -.-> A6[Counterargument Engine]
    end

    subgraph Durable Memory [State Isolation]
        F --> S[to_durable_record]
        S --> M[(Authoritative Memory Store)]
    end
```

## Architectural Invariants
1. **Never Invent Verification:** The auditor can downgrade confidence, request revisions, or reject conclusions, but is strictly prohibited from fabricating evidence or flipping unverified evidence to verified.
2. **Strict Simulation Encapsulation:** Any premise originating from sandbox runs must bear `is_simulation=True` and `simulation_context`. Unflagged simulation premises are treated as critical `SIMULATION_LEAKAGE` violations.
3. **CoT / Scratchpad Isolation:** Raw intermediate reasoning, critique arguments, and alternative drafts are ephemeral and must never leak into durable knowledge stores.
4. **Resource Bounds (Phase 4):** Execution bounded by max iterations, global token limits, and wall-clock timeouts.
