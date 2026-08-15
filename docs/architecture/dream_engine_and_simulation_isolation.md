# Architecture: Dream Engine & Simulation Isolation (Phase 5)

## 1. System Architecture Overview

```text
+-------------------------------------------------------------+
|                     Persistent Memory                       |
|   (Authoritative SQLite: Episodic, Semantic, Procedural)    |
+------------------------------+------------------------------+
                               |
                               v (Anchor Concepts)
+-------------------------------------------------------------+
|                     Novelty Generator                       |
|             (Novelty Seeds & Creative Prompts)              |
+------------------------------+------------------------------+
                               |
                               v
+-------------------------------------------------------------+
|                  Dream Scenario Generator                   |
|        (Budget: max_tokens <= 3000, Temperature: 0.85)      |
+------------------------------+------------------------------+
                               |
                               v (DreamScenario: is_simulation=True)
+-------------------------------------------------------------+
|                     Bounded Simulator                       |
|     - Max Steps: 5                                          |
|     - Time Limit: 10s                                       |
|     - Invariant: Bounded Sandbox Execution                  |
+------------------------------+------------------------------+
                               |
                               v (Hypothesis Candidates)
+-------------------------------------------------------------+
|               Hypothesis & Verification Queue               |
|      (status: HYPOTHESIS, requires_verification=True)       |
+-------------------------------------------------------------+
                               |
                               X (BLOCKED: Direct Fact Injection)
                               v
               [SimulationContaminationError]
```

## 2. Isolation & Contamination Guardrails

1. **Storage Layer Interceptor**:
   Any attempt to write a memory record tagged with `is_simulation=True` or `source_type="simulation"` with `status="VERIFIED"` or `verification_state="VERIFIED"` is immediately blocked by `SimulationIsolationValidator` and raises `SimulationContaminationError`.

2. **Default Factual Retrieval Exclusion**:
   All standard memory queries in `SQLiteMemoryStore` and `HybridRetrievalEngine` enforce `is_simulation == False` by default (`include_simulations=False`). Simulations are only returned when callers explicitly set `include_simulations=True` or `only_simulations=True`.

3. **Hypothesis vs Fact Invariant**:
   Dream reflections produce `HypothesisCandidate` records routed to Phase 3/6 verification queues. Dreams NEVER update verified facts directly, never modify model weights, and never bypass verification.
