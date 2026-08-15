# Dream Reflection & Hypothesis Verification Queue Architecture

## 1. Architectural Overview

The Phase 5 Dream Reflection and Hypothesis Queue subsystem bridges the gap between isolated counterfactual simulations and empirical learning/verification in Project NOVA:

```mermaid
flowchart TD
    SIM[Bounded Simulation Result] --> CRIT[Consolidator & Reflection Engine]
    CRIT -->|1. Pattern Extraction| PAT[Novel Patterns & Invariants]
    CRIT -->|2. Question Synthesis| QUES[Unresolved Questions & Explanations]
    CRIT -->|3. Hypothesis Formulation| HYP[1-3 Hypothesis Candidates]
    
    HYP -->|Strict Dream Provenance| QUEUE[Hypothesis Verification Queue]
    
    subgraph "Verification Gateway (Firewall)"
        QUEUE -->|Deterministic Priority/FIFO| ROUTE[Phase 3 / Phase 6 Verification Pipeline]
        ROUTE -->|Evidence Found| RES[Resolved: Promotion to Factual Memory via Verifier]
        ROUTE -->|No Evidence / Refuted| REJ[Rejected: Error Journal / Deprecated Hypothesis]
    end
    
    subgraph "Anti-Contamination Rule"
        HYP -.->|BLOCKED by Validation| FACT[(Authoritative Factual SQLite Store)]
    end
```

---

## 2. Core Design Principles & Anti-Contamination Firewalls

1. **Non-Forced Hypothesis Generation:**
   Dream simulations that produce trivial loops, zero state perturbations, or uninformative outputs do not manufacture artificial hypotheses. The consolidator flags `has_actionable_hypotheses = False`.

2. **Immutable Provenance Contract:**
   Every candidate hypothesis generated from a simulation retains:
   - `dream_id`: Lineage back to origin scenario.
   - `parent_memory_refs`: Concepts utilized to seed the counterfactual scenario.
   - `status = "HYPOTHESIS"`: Explicit unverified state.
   - Initial confidence initialized to low baseline ($\sim 0.35$).

3. **Deterministic Priority Dispatching:**
   The `HypothesisQueue` schedules items deterministically according to:
   - Priority weight descending: `CRITICAL (4)` > `HIGH (3)` > `MEDIUM (2)` > `LOW (1)`
   - Arrival timestamp ascending: FIFO tie-breaking for equal priority items.

4. **Zero-Trust Verification Firewall:**
   No hypothesis from a dream simulation can ever enter durable factual storage or transition to `VERIFIED` state automatically. All candidate hypotheses must undergo formal evidence appraisal in the verification engine.
