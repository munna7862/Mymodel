# Sprint 26 Architecture: Autonomous ReAct Multi-Step Tool Planner & Execution DAG

## System Overview

Sprint 26 delivers an enterprise-grade cognitive ReAct (Reasoning + Acting) execution architecture. It deconstructs arbitrary user research objectives into dependency-ordered Directed Acyclic Graphs (DAGs), coordinates concurrent tool execution with capability verification, detects and breaks infinite loops, and maintains filesystem safety through atomic snapshots and rollback guards.

```mermaid
graph TD
    User([Human PO / CLI]) -->|Goal Query| Planner[ReActPlanner]
    Planner -->|Decompose & Reason| DAG[PlanDAG: Steps & ThoughtTraces]
    DAG -->|Topological Layers| Runner[ToolDAGRunner]
    
    subgraph Execution & Safety Isolation
        Snapshot[WorkspaceSnapshotManager] -->|1. Baseline Pre-Snapshot| Runner
        Runner -->|2. Concurrent Batch| CB[LoopCircuitBreaker]
        CB -->|3. Policy & Sandbox Check| ToolReg[ToolRegistry]
        ToolReg -->|4. Sandboxed Execution| Tools[Filesystem / Web / Shell Tools]
        Tools -->|5. Output Schema Validation| Runner
    end
    
    Runner -->|On Step Failure / Cascade| Replan{Dynamic Replan?}
    Replan -->|Yes: Recover Step| Planner
    Replan -->|No: Abort & Rollback| Rollback[Atomic Rollback Engine]
    Rollback -->|Revert Files & Clean Artifacts| Workspace[(Workspace Filesystem)]
    Runner -->|On Success / Rollback| AuditLog[data/security/tool_audit.log]
    Runner -->|Synthesized Report| User
```

---

## Architectural Pillars

### 1. ReAct Goal Decomposition & Dynamic Replanning
- **Explicit Thought Traces:** For every execution step, `ReActPlanner` generates a structured `ThoughtTrace` recording *thought*, *action*, *parameters*, and *expected output* prior to execution.
- **Topological DAG Ordering:** Steps are scheduled in dependency-ordered parallel layers (`topological_sort()`). Root steps execute first, and downstream steps wait until prerequisite outputs are ready.
- **Inter-Step Data Pipelining:** Parameter substitution resolves templated expressions such as `{{step_1.output.file_path}}` across step transitions.
- **Dynamic In-Flight Replanning:** If an intermediate step fails, `replan()` creates a revised branch to retry or bypass the failure without restarting the entire DAG from scratch.

### 2. Multi-Tier Anti-Loop Circuit Breaker
- **Invocation Signature Hashing:** `LoopCircuitBreaker` computes deterministic SHA-256 signatures of `tool_name` and normalized JSON arguments.
- **Repetition Thresholding:** Trips and halts execution when the exact same tool and parameters are called $\ge 3$ times.
- **Failure Cascade Protection:** Halts execution if $\ge 3$ consecutive tool invocations result in exceptions.
- **Max Step Caps:** Hard upper bound on total DAG steps to prevent unbounded resource consumption.

### 3. Atomic Workspace Snapshots & Rollback Guard
- **Pre-Execution Baselining:** `WorkspaceSnapshotManager` captures SHA-256 hashes and file contents of the workspace prior to DAG execution, excluding transient caches (`.git`, `__pycache__`, etc.).
- **Real-Time Mutation Tracking:** Computes exact file diffs (`created`, `modified`, `deleted`) across the execution lifecycle.
- **Atomic Rollback:** If a step fails irrecoverably or the circuit breaker trips, all modified files are restored from stored baseline bytes, newly created files are safely unlinked, and deleted files are recreated.
- **Immutable Audit Logging:** All executions and file mutations are logged with timestamps in `data/security/tool_audit.log`.

### 4. Interactive CLI Orchestration
- `nova plan "<goal>"` supports `--dry-run` for plan preview, `--interactive` for step-by-step human confirmation, `--max-steps` for step bounds, and `--json` for programmatic integration.
- Directly integrated with `ResearchMissionRunner.execute_react_mission()` for seamless end-to-end autonomous research workflows.
