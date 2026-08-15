# Phase 5 Plan: Dream & Simulation Engine

## 1. Executive Objective
Implement Project NOVA's Dream Engine to run autonomous simulations, counterfactual scenarios, and creative conceptual synthesis while idle, with absolute architectural isolation ensuring simulation outputs can never directly pollute factual memory.

---

## 2. Technical Architecture & Simulation Isolation
```text
           MEMORY CONCEPTS + RANDOM NOVELTY SEED
                            │
                            ▼
                DREAM SCENARIO GENERATOR
                            │
                            ▼
              SIMULATION ENGINE EXECUTION
            (Generates narrative/experiment)
                            │
                            ▼
                    DREAM REFLECTION
            (Extracts insights / novel hypotheses)
                            │
                            ▼
               SIMULATION METADATA TAGGER
               (status = "SIMULATION" [STRICT])
                            │
            ┌───────────────┴───────────────┐
            ▼                               ▼
     DREAM MEMORY STORE              HYPOTHESIS QUEUE
    (Isolated from factual)         (Sent to Research Pipeline)
```

---

## 3. Scope & Deliverables
1. **Dream Generator (`src/nova/dreams/generator.py`):**
   * Combines unresolved memories with novelty seeds to create hypothetical "what-if" scenarios.
2. **Dream Simulator (`src/nova/dreams/simulator.py`):**
   * Executes simulations within a constrained token budget (`max_cycles: 3`, `max_tokens: 3000`).
3. **Dream Reflector & Consolidator (`src/nova/dreams/consolidator.py`):**
   * Identifies interesting insights and promotes them as `HYPOTHESIS` candidates for Phase 6 research, never as `VERIFIED` facts.
4. **Isolation Guardrails (`src/nova/memory/isolation.py`):**
   * Strict database-level checks asserting `is_simulation == True` on all dream records.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] 100% of dream artifacts are tagged with `status: SIMULATION`.
- [ ] Standard factual retrieval queries completely filter out simulation records unless `include_simulations=True` is explicitly specified.
- [ ] Meaningful hypotheses are successfully routed to the research queue without modifying model weights or verified memory.
- [ ] Test suite verifies isolation boundaries and simulation-to-hypothesis conversion.
