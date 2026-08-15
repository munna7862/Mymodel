# Architecture Specification: Champion Model Registry, Canary Promotion & Rollback Engine

## System Overview & Objectives
Sprint 17 introduces the automated, versioned model governance system for Project NOVA 2.0. It bridges the gap between offline candidate evaluation and live champion serving by enforcing strict promotion criteria, canary health checks, atomic pointer-based model activation, and recoverable rollbacks.

```mermaid
flowchart TD
    subgraph Candidate Evaluation
        Cand[Candidate Model Adapter] --> Comp[Comparative Evaluator]
        ChampBase[Active Champion Baseline] --> Comp
        Bench[Protected Benchmark Suite] --> Comp
        Comp --> Report[CandidateComparisonReport]
    end

    subgraph Promotion Policy Engine
        Report --> Policy[Promotion Policy Gate]
        Policy -->|Hard Fail > 0| RejectHF[REJECTED_HARD_FAIL]
        Policy -->|Critical Regr > 2%| RejectCR[REJECTED_CRITICAL_REGRESSION]
        Policy -->|Overall Delta < +3%| RejectST[REJECTED_SUBTHRESHOLD]
        Policy -->|Pass All Gates| Promotable[PROMOTABLE]
    end

    subgraph Versioned Model Registry
        Promotable --> Canary[Canary Health Probe]
        Canary -->|Probe Failed| Rev[Status: REVERTED]
        Canary -->|Probe Passed| VersionAlloc[Allocate Version v(N+1)]
        VersionAlloc --> Manifest[Append Version to Manifest]
        Manifest --> Pointer[Atomic Update: active_champion.json]
        Pointer --> Active[Active Champion Pointer]
    end

    subgraph Rollback Engine
        RuntimeErr[Runtime Anomaly / Operator Trigger] --> RB[Rollback Trigger]
        RB --> PrevChamp[Resolve Previous Champion Version]
        PrevChamp --> PointerRollback[Atomic Update: Pointer -> v(N-1)]
        PointerRollback --> Audit[Append RollbackEvent to Manifest]
    end
```

---

## Key Architectural Principles

1. **Pointer-Based Champion Resolution Over In-Place Overwrites:**
   - The directory `models/champion/` never undergoes destructive file overwrites.
   - Instead, `models/champion/active_champion.json` stores an atomic pointer pointing to the active version record in `models/registry/registry_manifest.json` and its immutable artifact directory.

2. **Multi-Factor Comparative Promotion Policy:**
   - Candidates are elevated only if they achieve $\ge +3.0\%$ overall improvement against the active champion.
   - Any critical regression $\ge 2.0\%$ on factuality, safety, or simulation reality separation results in immediate disqualification.
   - Hard fails (safety breaches, prompt injection vulnerabilities) override any high aggregate score.

3. **Canary Pre-Activation Verification:**
   - Before the active pointer is shifted, an automated canary probe executes a health check against the candidate to ensure runtime stability and SLA compliance.

4. **Guaranteed Rollback State Machine:**
   - Every historical champion version is retained with complete lineage hashes (model hash, adapter hash, dataset hash, benchmark hash).
   - Rollback operations atomically switch the active pointer and record an immutable `RollbackEvent`.
