# Phase 6 Plan: Multi-Agent Cognitive System (Researcher, Critic, Simulator, Verifier)

## 1. Executive Objective
Implement a multi-agent consensus system by utilizing the single local Dolphin 3B model sequentially across specialized personas (Researcher, Critic, Simulator, Verifier) to evaluate complex claims without exceeding the 6GB VRAM limit on the RTX 3050.

---

## 2. Technical Architecture & Sequential Execution
```text
                          NOVA ORCHESTRATOR
                                 │
                 ┌───────────────┴───────────────┐
                 ▼ (Step 1)                      ▼ (Step 2)
            RESEARCHER                         CRITIC
       (Gathers facts & evidence)       (Attacks assumptions & bias)
                 │                               │
                 └───────────────┬───────────────┘
                                 ▼ (Step 3)
                             SIMULATOR
                     (Tests edge scenarios)
                                 │
                                 ▼ (Step 4)
                             VERIFIER
             (Synthesizes evidence & assigns final score)
                                 │
                                 ▼
                     CONSENSUS REPORT / OUTPUT
```

### VRAM Preservation Constraint:
To maintain $\le 3.5\text{ GB}$ VRAM, the system **MUST NOT** spawn parallel model instances. Instead, it reuses the single Ollama context across sequential prompt templates, clearing temporary context buffers between steps.

---

## 3. Scope & Deliverables
1. **Agent Role Prompts & Logic (`src/nova/agents/`):**
   * `researcher.py`: Formulates queries, gathers internal evidence and external search records.
   * `critic.py`: Adversarial debater evaluating claim soundness.
   * `simulator.py`: Explores counterfactual consequences.
   * `verifier.py`: Evaluates researcher vs critic vs simulator outputs to produce consensus.
2. **Sequential Multi-Agent Coordinator (`src/nova/agents/coordinator.py`):**
   * Manages handoff sequence, intermediate memory serialization, and token budgets.
3. **Consensus & Truth Resolution (`src/nova/agents/consensus.py`):**
   * Output schema: `{ claim, status, evidence_score, critic_notes, consensus_level }`.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] Claims submitted to multi-agent consensus produce structured reports evaluating counterarguments.
- [ ] VRAM usage during multi-agent evaluation remains strictly within the 6GB envelope ($\le 4.0\text{ GB}$).
- [ ] Tests verify sequential execution, role switching, and graceful failure if any step times out.
