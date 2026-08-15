# Controlled Self-Improvement Engine Architecture — Phase 11 / Sprint 18

## 1. Overview & Architectural Goals

The **Controlled Self-Improvement Engine** provides an autonomous, measurable, and strictly regulated refinement subsystem for Project NOVA. It enables self-optimization across retrieval configurations, prompt templates, and helper code *without* ever permitting silent mutations to live production systems or compromising core safety policies.

```mermaid
sequenceDiagram
    autonumber
    actor Trigger as Error Journal / Bottleneck Trigger
    participant Pipe as Proposal Pipeline (diff_logger)
    participant Engine as Optimization Engine (Param / Prompt / Code)
    participant Sand as Hardened Sandbox (AST + Subprocess)
    participant Bench as Fixed Protected Benchmark
    participant Store as Proposal Store & Ledger
    actor PO as Human Product Owner

    Trigger->>Engine: Initiate Optimization Cycle
    Engine->>Bench: Evaluate Immutable Baseline Score
    Engine->>Engine: Generate Candidate Mutations
    Engine->>Sand: Submit Candidate for AST Security Analysis
    alt AST Security Violation Detected
        Sand-->>Engine: Reject with Security Violation
        Engine->>Pipe: Build REJECTED Proposal
    else AST Safe
        Sand->>Sand: Run Candidate Out-of-Process with Timeout
        Sand-->>Engine: Execution Results & Latency Metrics
        Engine->>Bench: Score Candidate against Fixed Benchmarks
        Engine->>Pipe: Compute Unified Diff & Metric Deltas
    end

    Pipe->>Store: Register ImprovementProposal with Provenance Hashes

    alt Risk Tier 1 (Low Risk & Meets Target & 0 Regressions)
        Store->>Store: AUTO_APPROVED / APPLIED (Atomic Swap + Backup)
    else Risk Tier 2 (Approval Required)
        Store->>PO: AWAITING_APPROVAL (Presents Unified Diff + Metrics)
        PO->>Store: approve_proposal(token, approved_by)
        Store->>Store: Apply Candidate to Target Path
    else Risk Tier 3 (Forbidden Asset)
        Store-->>Engine: ForbiddenTierModificationError (Unconditional Rejection)
    end
```

---

## 2. Risk-Tiering Firewall Specification

| Risk Tier | Scope & Target Types | Autonomy Level | Approval Required | Reversion Guarantee |
| :--- | :--- | :--- | :--- | :--- |
| **Tier 1 (Auto-Eligible)** | Retrieval weights, non-critical thresholds, prompt variants | Automatic if score improvement $\ge +3.0\%$ and zero regression | No (automated gate) | Atomic swap with backup artifact |
| **Tier 2 (Human Approval)** | Agent persona prompts, orchestration logic, helper code, system configs | Candidate generated and evaluated; requires PO sign-off | **YES** (explicit approval token) | Atomic swap with backup artifact |
| **Tier 3 (Forbidden Assets)** | Security policies, credential handlers, protected benchmarks, promotion policies, shutdown controls | **Zero Autonomy**; strictly immutable | **CANNOT BE APPROVED**; blocked by firewall | Immediate rejection & security alert |

---

## 3. Sandboxing & Isolation Architecture

1. **AST Static Vetting:** Inspects syntax tree before any execution; blocks forbidden builtins (`eval`, `exec`, `globals`, `open` in write modes) and disallowed modules (`os`, `sys`, `subprocess`, `socket`, `ctypes`).
2. **Subprocess Boundary:** Candidate helper code executes out-of-process in a dedicated ephemeral subprocess, ensuring `sys.modules` and live heap memory remain unpolluted.
3. **Execution Guards:** Strict timeout enforcement ($3.0$ seconds default) and scratch-directory confinement.
4. **Immutability Guarantee:** The live codebase in `src/nova/` is never touched during candidate evaluation. Application only occurs through atomic temporary file swaps with automatic backup creation.
