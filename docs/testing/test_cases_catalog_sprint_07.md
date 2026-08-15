# Test Cases Catalog — Sprint 07: Autonomous Thought Engine & Structured Cycles

## Document Metadata
- **Sprint:** Sprint 07 (Phase 4: Autonomous Thought Engine)
- **Author:** SDET Architect
- **Target Deliverables:** `src/nova/agent/thought_engine.py`, `src/nova/memory/thought_models.py`, `tests/unit/test_thought_engine.py`
- **Execution Target:** 100% Hermetic Unit & Integration Test Automation

---

## 1. Scope & Test Strategy Overview
The test strategy for Sprint 07 establishes deterministic validation for:
1. **Structured Thought Models & Step Transitions (`thought_models.py`, `thought_engine.py`)**:
   - Deterministic cognitive state machine: `SEED` $\rightarrow$ `RETRIEVAL` $\rightarrow$ `HYPOTHESIS` $\rightarrow$ `SELF_CRITIQUE` $\rightarrow$ `ALTERNATIVES` $\rightarrow$ `EVIDENCE_ASSESSMENT` $\rightarrow$ `NEXT_QUESTION` or `CONCLUSION`.
   - Durable structured outputs: Persisting validated conclusions, confidence ratings, and evidence references.
   - State isolation: Ensuring internal/hidden chain-of-thought scratchpads do not leak into long-term factual memory or durable training sets.
2. **Budgets, Loop Detection & Circuit Breakers (`thought_engine.py`)**:
   - Strict budget enforcement (`max_cycles = 5`, `max_generated_tokens = 4000`, configurable wall-clock timeout).
   - Loop/stagnation circuit breakers: State fingerprinting / hash tracking to prevent cognitive runaway and repetitive hallucination loops.
   - Mid-cycle asynchronous cancellation and graceful partial state capture.

---

## 2. Test Cases Catalog

### Category A: Structured Thought Cycle Flow & Step Transitions
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-THOUGHT-01** | Full Happy-Path Thought Cycle | Unresolved seed question: `"What caused the latency spike in service X?"` with mock model provider & retrieval. | Executes all stages sequentially (`SEED` $\rightarrow$ `RETRIEVAL` $\rightarrow$ `HYPOTHESIS` $\rightarrow$ `SELF_CRITIQUE` $\rightarrow$ `ALTERNATIVES` $\rightarrow$ `EVIDENCE_ASSESSMENT` $\rightarrow$ `CONCLUSION`). Returns `ThoughtRecord` with termination reason `CONCLUDED`. | Positive (Happy Path) |
| **TC-THOUGHT-02** | Multi-Cycle Hypothesis Refinement | Initial hypothesis rejected during self-critique/evidence assessment; triggers `NEXT_QUESTION` for Cycle 2. | Engine transitions to Cycle 2 with updated sub-question, refines hypothesis, and concludes in Cycle 2. | Positive (Happy Path) |
| **TC-THOUGHT-03** | Step-by-Step State Inspection | Thought engine configured with stage observer / callback listener. | Callback receives granular updates for each stage transition with stage-specific metadata and token usage metrics. | Positive (Observability) |
| **TC-THOUGHT-04** | Invalid / Empty Seed Question | Empty string or whitespace-only seed prompt. | Pydantic validation error or explicit `ValueError` raised before starting execution. | Negative (Error Handling) |
| **TC-THOUGHT-05** | Memory Retrieval Hook Failure | Memory store raises transient exception during retrieval stage. | Engine handles retrieval error gracefully, logs warning, and proceeds with available local context or triggers fallback. | Negative / Resilience |

---

### Category B: Budgets & Hard Circuit Breakers
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-BUDGET-01** | Max Cycles Circuit Breaker | `max_cycles = 3`. Model continuously generates `NEXT_QUESTION` without reaching conclusion. | Engine terminates strictly after 3 cycles with `ThoughtTerminationReason.MAX_CYCLES_EXCEEDED` and returns best-effort partial conclusions. | Boundary / Safety Gate |
| **TC-BUDGET-02** | Max Token Budget Circuit Breaker | `max_generated_tokens = 1000`. Step 1 generates 600 tokens, Step 2 attempts to generate 500 tokens. | Engine trips token circuit breaker immediately, stops further generation, and terminates with `ThoughtTerminationReason.TOKEN_BUDGET_EXCEEDED`. | Boundary / Safety Gate |
| **TC-BUDGET-03** | Wall-Clock Timeout Breaker | `timeout_seconds = 0.5`. Step simulation delayed by 1.0s. | Engine times out via `asyncio.wait_for` / timer check and terminates with `ThoughtTerminationReason.TIMEOUT`. | Boundary / Safety Gate |
| **TC-BUDGET-04** | Zero / Negative Budget Configuration | Configuration with `max_cycles = 0` or `max_generated_tokens = -10`. | Pydantic validation rejects configuration with `ValidationError`. | Negative (Error Handling) |
| **TC-BUDGET-05** | Token Tracking Accumulation Accuracy | 3 consecutive thought stages generating [120, 180, 250] tokens respectively. | `ThoughtRecord.total_tokens_used` equals exactly 550 tokens. | Positive (Audit Accuracy) |

---

### Category C: Reasoning Loop & Stagnation Detection
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-LOOP-01** | Exact Repeated Hypothesis Loop | Cycle 1 and Cycle 2 produce identical hypothesis text / semantic fingerprint. | Stagnation detector flags duplicate state, trips loop circuit breaker, and terminates with `ThoughtTerminationReason.LOOP_DETECTED`. | Positive / Anti-Runaway |
| **TC-LOOP-02** | Semantic Stagnation / Alternating Oscillations | Model oscillates between State A $\rightarrow$ State B $\rightarrow$ State A. | History state buffer detects periodic recurrence within window size, aborts runaway loop cleanly. | Boundary / Edge Case |
| **TC-LOOP-03** | Divergent / Evolving Hypotheses | Model generates distinct hypotheses across cycles with genuine new evidence. | Loop detector does not trip; execution proceeds unimpeded. | Positive (No False Positives) |

---

### Category D: Cancellation & Graceful Teardown
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-CANCEL-01** | Mid-Cycle Cancellation Trigger | Asynchronous task cancelled via `cancellation_token.cancel()` or `task.cancel()` during hypothesis stage. | Engine catches cancellation cleanly, releases locks, populates partial `ThoughtRecord` with `ThoughtTerminationReason.CANCELLED`, and raises no uncaught coroutine leaks. | Positive (Happy Path) |
| **TC-CANCEL-02** | Pre-Execution Cancellation | `cancellation_token` cancelled before calling `execute()`. | Engine detects pre-cancelled status, aborts immediately without making model calls. | Boundary / Edge Case |

---

### Category E: Structured Persistence & Chain-of-Thought Isolation
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-PERSIST-01** | Structured Conclusion Persistence | Thought cycle finishes with valid conclusion and 2 evidence refs. | `ThoughtConclusion` correctly contains `summary`, `confidence`, `evidence_refs`, and `metadata`. Durable record is serialized. | Positive (Happy Path) |
| **TC-PERSIST-02** | Raw CoT Scratchpad Isolation | Thought engine executes multi-step cycle with detailed intermediate reasoning scratchpads. | Durable exported conclusion and memory entries contain ONLY sanitized structured conclusions and evidence; `raw_chain_of_thought` is flagged ephemeral and excluded from durable storage. | Positive / Security Guardrail |
| **TC-PERSIST-03** | Memory Store Integration | `ThoughtEngine` connected to SQLite / Memory store. | Saves structured thought session record to database; queryable by `session_id`, `seed_prompt`, and `timestamp`. | Integration (Persistence) |

---

## 3. Test Automation Quality Gate Criteria
1. 100% green pass rate across `tests/unit/test_thought_engine.py` and entire project regression suite.
2. Zero network calls (hermetic mocks for model provider and embeddings).
3. Complete circuit breaker verification under extreme boundary conditions.
