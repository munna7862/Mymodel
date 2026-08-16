# Phase 18 Architecture Plan: Autonomous ReAct Multi-Step Tool Planner & Execution DAG

## Overview & Goal
Transform Project NOVA into an autonomous embodied problem solver by introducing a dynamic ReAct (Reasoning + Acting) task planner that breaks high-level research missions into dependency-ordered Directed Acyclic Graphs (DAG) of sandboxed tool actions, with intermediate output verification, circuit breakers, and atomic workspace rollbacks.

---

## Technical Challenges & Architecture Guardrails

1. **Dynamic Task Decomposition:** Transforming ambiguous user commands into ordered tool graphs with precise input/output parameter wiring.
2. **Intermediate Output Verification:** Validating tool outputs before passing them as inputs to subsequent tools, triggering dynamic replanning on failures.
3. **Infinite Loop Circuit Breakers:** Detecting repetitive tool invocations or cyclical arguments and terminating safely.
4. **Workspace Snapshotting & Safety Rollback:** Ensuring multi-step file/shell modifications can be completely rolled back if an unrecoverable failure occurs mid-plan.

---

## Sprint Mapping & Deliverables

| Sprint | Focus Area | Core Deliverables | Estimated Effort |
|---|---|---|---|
| **Sprint 26** | **Autonomous ReAct Tool Planner & Execution DAG** | - `ReActPlanner`<br>- `ToolDAGRunner`<br>- `WorkspaceSnapshotManager`<br>- CLI command `nova plan` | 5–6 Days |

---

## Component Architecture

```mermaid
flowchart TD
    GOAL[Complex User / Mission Goal] --> PLANNER[ReActPlanner]
    PLANNER --> DAG[Execution DAG]
    DAG --> SNAPSHOT[WorkspaceSnapshotManager (Pre-Run Snapshot)]
    SNAPSHOT --> RUNNER[ToolDAGRunner]
    RUNNER --> STEP1[Tool Step 1]
    STEP1 --> VERIFY1[Output Verifier]
    VERIFY1 -->|Pass| STEP2[Tool Step 2]
    VERIFY1 -->|Fail| REPLAN[Dynamic Replanner]
    STEP2 --> RESULT[Final Task Deliverable]
    RUNNER -.->|Critical Error| ROLLBACK[Atomic Workspace Rollback]
```
