# Architecture Design — Sprint 06: Contradiction Engine & Error Journal

## 1. Executive Architectural Summary
Sprint 06 delivers two foundational components for Project NOVA's epistemic integrity:
1. **Contradiction Detection Engine (`src/nova/learning/contradiction.py`)**: Realizes an active semantic conflict detection and dual-version history preservation pipeline that prevents silent knowledge overwrites and guarantees that ungrounded model confidence cannot corrupt verified memories.
2. **Persistent Error Journal & Prevention Rules (`src/nova/metacognition/error_journal.py`)**: Provides an auditable lifecycle for recording system errors, user corrections, root causes, and contextual prevention rules that steer generation without mutating verified memory stores.

---

## 2. Component Architecture & Workflow

```mermaid
flowchart TD
    subgraph Learning Subsystem
        A[Incoming Claim / Observation] --> B[ContradictionDetector]
        M[(Verified Memory Store)] --> B
        B -->|Conflict Detected| C[ConflictResolver]
        B -->|No Conflict / Corroboration| D[Store as Observed / Verified]
        C --> E[Preserve Prior Snapshot History]
        C --> F{Authoritative Grounded?}
        F -->|Yes: User Correction / Tool| G[Mark Prior as SUPERSEDED / New as VERIFIED]
        F -->|No: Model Output vs Verified| H[Reject New Claim as CONTRADICTED / Keep Old VERIFIED]
        F -->|Ambiguous / Equal Sources| I[Mark Both as CONTRADICTED / Flag Arbitration]
    end

    subgraph Metacognition Subsystem
        J[Error / Correction Event] --> K[ErrorJournalStore]
        K --> L[(Persistent Error Journal Storage)]
        K --> N[PreventionRuleEngine]
        N -->|Contextual Guidance| O[Agent Generation Prompt / Context]
        N -.->|Non-Mutating Isolation| M
    end
```

---

## 3. Key Design Decisions & Guarantees
- **Historical Immutability:** Old claims are never overwritten or deleted. When superseded, they transition to `VerificationState.SUPERSEDED` and retain an immutable snapshot of their historical state and evidence links.
- **Confidence Decoupling:** Model confidence is strictly an estimation heuristic ($[0.0, 1.0]$) and does not confer authoritative truth. A model claiming something with confidence $0.99$ cannot override a `VERIFIED` memory without empirical proof.
- **Contextual Prevention Isolation:** Prevention rules serve as soft steering heuristics during prompt construction and reasoning, completely separated from hard factual knowledge stores.
