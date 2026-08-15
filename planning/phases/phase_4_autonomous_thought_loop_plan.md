# Phase 4 Plan: Autonomous Thought Engine & Self-Criticism

## 1. Executive Objective
Build an autonomous thought generation system that operates during idle periods using structured, multi-step cognitive cycles rather than uncontrolled recursive token loops, preventing hallucination drift and error amplification.

---

## 2. Technical Architecture & Thought Pipeline
```text
           [UNRESOLVED QUESTION / MEMORY SEED]
                            │
                            ▼
                     RETRIEVE MEMORY
                            │
                            ▼
                   GENERATE HYPOTHESIS
                            │
                            ▼
                     SELF-CRITIC AUDIT
     (Searches for bias, hallucination, circular reasoning)
                            │
                            ▼
              EXPLORE ALTERNATIVE HYPOTHESES
                            │
                            ▼
               EVALUATE & ASSIGN CONFIDENCE
                            │
                            ▼
              FORMULATE NEXT RESEARCH QUESTION
                            │
                            ▼
                   PERSIST THOUGHT RECORD
```

---

## 3. Scope & Deliverables
1. **Thought Cycle Orchestrator (`src/nova/agent/thought_engine.py`):**
   * Manages thought iterations with strict bounds (`max_cycles: 5`, `max_tokens: 4000`).
2. **Self-Critic Subsystem (`src/nova/metacognition/self_critic.py`):**
   * Specialized auditing prompt checking for:
     * Unsupported assumptions.
     * Memory contamination / simulation leakage.
     * Overconfidence and circular reasoning.
3. **Thought Data Model (`src/nova/memory/thought_models.py`):**
   * Schema: `{ thought_id, seed, hypothesis, counterarguments, alternatives, evidence, confidence, status, next_question, timestamp }`.
4. **Safety & Loop Circuit Breakers:**
   * Divergence detection, maximum cycle timeouts, and instant cancellation on user interaction.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] Thought loop executes structured steps without recursive degradation or infinite loops.
- [ ] Self-critic correctly lowers confidence when unsupported assertions are made.
- [ ] Circuit breaker halts background thoughts when max iterations or token budgets are reached.
- [ ] Automated tests verify cycle termination, model schema validation, and user interrupt triggers.
