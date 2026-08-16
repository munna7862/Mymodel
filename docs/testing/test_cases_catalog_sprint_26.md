# Sprint 26: Pre-Development Test Cases Catalog

## Document Metadata
- **Sprint:** Sprint 26 (Autonomous ReAct Multi-Step Tool Planner & Execution DAG)
- **Phase:** Phase 18 (Autonomous ReAct Multi-Step Tool Planner & Execution DAG)
- **Author:** SDET Architect
- **Status:** APPROVED & LOCKED FOR IMPLEMENTATION

---

## 1. Test Architecture & Scope

This catalog specifies the test cases, validation contracts, and quality gates for Sprint 26 deliverables:
1. `src/nova/agent/react_planner.py` & `src/nova/agent/schemas.py`:
   - `ReActPlanner` decomposing high-level research and operational goals into a structured `PlanDAG`.
   - ReAct reasoning generation producing explicit `ThoughtTrace` records (*"Thought: ... Action: ... Expected Output: ..."*).
   - Dynamic replanning engine (`replan()`) generating revised downstream steps when tools return errors or incomplete outputs.
   - Strict Pydantic models: `PlanDAG`, `PlanStep`, `StepDependency`, `StepStatus`, `ThoughtTrace`, `ReActPlanResult`.
2. `src/nova/agent/dag_runner.py` & `src/nova/agent/circuit_breaker.py`:
   - `ToolDAGRunner` managing topological execution, scheduling concurrent independent steps, and enforcing sequential order for dependent steps.
   - Inter-step data binding and parameter substitution (resolving placeholders like `{{step_1.output.result}}`).
   - Step output contract validation before downstream consumption.
   - `LoopCircuitBreaker` guarding against cyclical dependencies, identical argument repetition loops, and consecutive tool failure cascades.
3. `src/nova/agent/snapshot_manager.py`:
   - `WorkspaceSnapshotManager` taking baseline filesystem snapshots (hashes, file existence).
   - Real-time mutation tracking across file creations, modifications, and deletions.
   - Atomic rollback engine restoring workspace files cleanly to pre-execution state upon failure or circuit breaker trip.
   - Immutable audit logging of all step diffs and executions in `data/security/tool_audit.log`.
4. `src/nova/cli/plan_cmd.py` & CLI Orchestration:
   - CLI command `nova plan "<goal>" [--interactive] [--dry-run] [--max-steps 10] [--json]`.
   - ASCII DAG dependency tree rendering and live execution progress.
   - Interactive human-in-the-loop step approval/rejection.
   - Seamless integration with `ResearchMissionRunner` and `NovaOrchestrator`.

---

## 2. Test Cases Specification

### Suite 26.1: Dynamic ReAct Goal Decomposition & Planner (`test_react_planner.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-26.1.01` | Positive | Deconstruct linear multi-step goal into valid `PlanDAG` with sequential dependencies. | Returns `PlanDAG` containing ordered `PlanStep` nodes with explicit dependency IDs. |
| `TC-26.1.02` | Positive | Deconstruct branched goal into `PlanDAG` with parallel independent steps converging on a final step. | Generates DAG with multiple root steps and downstream nodes correctly specifying dependency list. |
| `TC-26.1.03` | Positive | Generate ReAct reasoning trace with Thought, Tool Action, Parameters, and Expected Output. | Produces structured `ThoughtTrace` with non-empty thought rationale and validated tool inputs. |
| `TC-26.1.04` | Positive | Dynamic replanning when an intermediate step produces unexpected/partial output. | `replan()` generates revised remaining `PlanDAG` incorporating previous step's actual output context. |
| `TC-26.1.05` | Negative | Handle LLM generating invalid tool name or unregistered tool in plan step. | Planner validates tool against `ToolRegistry`, rejects unknown tool, or triggers self-correction prompt. |
| `TC-26.1.06` | Negative | Handle LLM hallucinating cyclical dependencies in generated plan. | Topological cycle detector identifies cycle and raises `CyclicPlanError` or triggers automatic replan. |
| `TC-26.1.07` | Boundary | Goal requiring zero tool actions (pure conversational or direct answer). | Generates single-node DAG or direct resolution without unnecessary tool execution. |
| `TC-26.1.08` | Boundary | Goal reaching max-steps ceiling limit. | Respects `max_steps` constraint and truncates or consolidates plan steps. |

---

### Suite 26.2: Tool Execution DAG Runner & Circuit Breakers (`test_dag_runner.py`, `test_circuit_breaker.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-26.2.01` | Positive | Execute sequential DAG where Step 2 consumes output of Step 1. | Step 1 executes, its output is injected into Step 2 inputs via placeholder substitution, and Step 2 executes successfully. |
| `TC-26.2.02` | Positive | Concurrently execute independent DAG steps in parallel. | Parallel branches run asynchronously via `asyncio.gather`, completing faster than sequential execution. |
| `TC-26.2.03` | Positive | Step-by-step output contract validation against tool result schema. | Validates output format; valid outputs pass cleanly to subsequent steps. |
| `TC-26.2.04` | Positive | `LoopCircuitBreaker` tracks unique tool call signatures (tool_name + hash(args)). | Records invocation history and detects repetitive call patterns. |
| `TC-26.2.05` | Negative | Step output contract failure (tool returns malformed or unexpected data). | Intercepts invalid output, marks step as `FAILED`, and prevents corrupted data propagation to downstream steps. |
| `TC-26.2.06` | Negative | `LoopCircuitBreaker` triggers on repeated identical tool call with failing arguments. | Reaches `max_repeated_calls` threshold, trips circuit breaker, and halts execution raising `CircuitBreakerTriggeredError`. |
| `TC-26.2.07` | Negative | `LoopCircuitBreaker` triggers on consecutive cascading tool errors. | Reaches `consecutive_failure_threshold` and aborts DAG execution. |
| `TC-26.2.08` | Boundary | Empty DAG or single isolated step execution. | Executes cleanly and returns completed execution report with execution metrics. |

---

### Suite 26.3: Atomic Workspace Snapshots & Rollback Guard (`test_snapshot_manager.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-26.3.01` | Positive | Capture baseline snapshot of target directory before plan execution. | Records file paths, existence, and SHA-256 content hashes in memory/snapshot record. |
| `TC-26.3.02` | Positive | Track file modifications during tool execution (edits, creations, deletions). | Accurately categorizes modified files, newly created files, and deleted files. |
| `TC-26.3.03` | Positive | Atomic rollback on DAG execution failure: revert modified files to baseline. | Restores original content for modified files, removes created files, and restores deleted files. |
| `TC-26.3.04` | Positive | Record structured audit log in `data/security/tool_audit.log`. | Appends timestamped JSON/log entry containing goal, tool actions, file diffs, and execution status. |
| `TC-26.3.05` | Negative | Attempt snapshot of forbidden or protected system directories outside workspace root. | Security path validator denies snapshot and raises `SecurityViolationError`. |
| `TC-26.3.06` | Negative | Rollback when a created file is locked or read-only. | Handles file permission gracefully, applies force remove if permissible, and logs audit alert. |
| `TC-26.3.07` | Boundary | Plan execution completes with zero filesystem mutations. | Snapshot manager detects zero diffs and logs clean execution without unnecessary disk writes. |

---

### Suite 26.4: CLI & Interactive Tool Orchestrator (`test_cli_plan.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-26.4.01` | Positive | Execute `nova plan "<goal>" --dry-run` from CLI. | Generates and prints ASCII DAG plan graph and reasoning trace without executing tools. |
| `TC-26.4.02` | Positive | Execute `nova plan "<goal>" --json` from CLI. | Outputs JSON-formatted plan DAG and step metadata. |
| `TC-26.4.03` | Positive | Interactive mode: user confirms step execution prompt with 'y'. | Executes confirmed step and proceeds to next step in DAG. |
| `TC-26.4.04` | Positive | Interactive mode: user rejects step execution prompt with 'n'. | Aborts or skips step, triggers rollback if requested, and outputs status cleanly. |
| `TC-26.4.05` | Negative | CLI invoked with empty goal string or invalid options. | Displays clear error message and CLI usage help. |

---

### Suite 26.5: End-to-End Integration Pipeline (`test_react_dag_execution_pipeline.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-26.5.01` | Positive | End-to-End ReAct execution: Plan generation $\rightarrow$ Snapshot $\rightarrow$ Multi-step DAG execution $\rightarrow$ Result synthesis. | Entire pipeline executes autonomously, produces correct end result, and records audit trail. |
| `TC-26.5.02` | Positive | End-to-End Dynamic Replanning: Step fails $\rightarrow$ Replanner revises remaining steps $\rightarrow$ DAG runner resumes and completes goal. | Plan adapts dynamically in-flight and achieves goal despite intermediate tool failure. |
| `TC-26.5.03` | Positive | End-to-End Failure Rollback: Fatal tool failure trips circuit breaker $\rightarrow$ Workspace snapshot restores clean baseline $\rightarrow$ Audit log records failure. | Workspace is completely clean of partial artifacts; audit log contains full forensic trace. |
| `TC-26.5.04` | Positive | Seamless integration with `ResearchMissionRunner` and `NovaOrchestrator`. | `NovaOrchestrator` invokes `ReActPlanner` and `ToolDAGRunner` as part of autonomous research missions. |

---

## 3. SDET Quality Gate Acceptance Criteria

For Sprint 26 code to pass the SDET Quality Gate:
1. All unit and integration test scripts must strictly adhere to the AAA (Arrange-Act-Assert) pattern.
2. 100% of tests must run offline hermetically using mocks for external models or network access.
3. Zero test flakiness or non-deterministic race conditions.
4. Total test suite across repository must execute cleanly with 100% green pass rate (0 failures).
