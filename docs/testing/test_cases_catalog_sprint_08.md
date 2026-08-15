# Test Cases Catalog — Sprint 08: Metacognition, Self-Criticism & Refinement

## Document Metadata
- **Sprint:** Sprint 08 (Phase 4: Autonomous Thought Engine)
- **Author:** SDET Architect
- **Target Deliverables:** `src/nova/metacognition/self_critic.py`, `src/nova/metacognition/refinement.py`, `tests/unit/test_self_critic.py`, `tests/unit/test_refinement.py`
- **Execution Target:** 100% Hermetic Unit & Integration Test Automation

---

## 1. Scope & Test Strategy Overview
The test strategy for Sprint 08 establishes comprehensive, deterministic validation for the metacognition, self-criticism, and structured refinement subsystems:

1. **Self-Critic Auditor (`self_critic.py`)**:
   - **Unsupported Assumptions Detection:** Heuristic and semantic detection of unwarranted premise claims lacking ground evidence or citation.
   - **Evidence Strength Evaluation:** Multi-factor scoring of evidence credibility, relevance, corroboration, and source specificity. Missing or fabricated sources must trigger confidence downgrades.
   - **Counterarguments & Contradictions:** Evaluating counter-claims and identifying logical incompatibilities or internal contradictions between premises, evidence, and conclusions.
   - **Circularity Detection:** Detecting circular definitions and petitio principii reasoning fixtures (where conclusion is presupposed in the premise) and rejecting or reducing confidence.
   - **Simulation Boundaries & Leakage:** Flagging ungrounded simulation assertions; requiring explicit simulation context tags; preventing hypothetical state leakage into factual conclusions.
   - **No Invented Verification Rule:** The critic may reduce confidence or reject conclusions, but must NEVER fabricate verification or synthesize fake evidence.

2. **Structured Refinement Pipeline (`refinement.py`)**:
   - Deterministic execution of the pipeline: `DRAFT → CRITIC → ALTERNATIVES → EVIDENCE CHECK → FINAL`.
   - **State Isolation & Durable Persistence:** Sanitizing output so final persisted records contain only synthesized conclusions, confidence scores, and evidence references, strictly isolating internal scratchpad/criticism tokens.
   - **Phase 4 Resource Budgets:** Enforcing token limits, iteration bounds, and execution timeouts.

---

## 2. Test Cases Catalog

### Category A: Self-Criticism & Flaw Detection
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-CRITIC-01** | Unsupported Assumption Detection | Thought candidate asserting: *"Since all users love dark mode, we should disable light mode."* with zero supporting evidence. | Critic flags `CritiqueCategory.UNSUPPORTED_ASSUMPTION`, reports issue, and reduces candidate confidence score. | Positive (Audit) |
| **TC-CRITIC-02** | Evidence Strength & Grounding Evaluation | Candidate supported by high-quality verified evidence vs. unverified vague evidence. | Critic scores evidence appropriately (`EvidenceAssessment.strength_score`), penalizing unverified or weak evidence refs. | Positive (Scoring) |
| **TC-CRITIC-03** | Counterargument Exploration | Thought candidate presenting a one-sided hypothesis. | Critic identifies salient counterarguments/counter-hypotheses and notes them in `CritiqueReport`. | Positive (Robustness) |
| **TC-CRITIC-04** | Direct Contradiction Detection | Candidate asserting premise *"System memory is 8GB"* and conclusion *"Allocating 16GB RAM is completely safe."* | Critic flags `CritiqueCategory.CONTRADICTION`, issues severe penalty or `REJECT` verdict. | Positive (Logical Validity) |
| **TC-CRITIC-05** | Circular Reasoning Fixture Detection | Circular argument: *"The tool is fast because it executes quickly, and its swift execution proves its speed."* | Critic flags `CritiqueCategory.CIRCULARITY`, reduces confidence below acceptance threshold or marks verdict as `REJECT`. | Positive (Fallacy Detection) |
| **TC-CRITIC-06** | Simulation Leakage Prevention | Candidate incorporating simulation premise *"In sandbox scenario Alpha, the server exploded"* into factual conclusion *"Production server is offline"* without simulation context tag. | Critic flags `CritiqueCategory.SIMULATION_LEAKAGE`, rejects factual conclusion or demands explicit `simulation_context` encapsulation. | Positive (Safety / Boundaries) |
| **TC-CRITIC-07** | Legitimate Simulation with Explicit Context | Candidate with explicit `is_simulation=True` and `simulation_context="Scenario Alpha"`. | Critic validates simulation boundary adherence and does not falsely flag leakage. | Positive (Happy Path) |
| **TC-CRITIC-08** | No Invented Verification Invariant | Thought candidate with unverified assertion submitted to critic. | Critic lowers confidence or rejects candidate, but `verified` flag remains `False` and no fabricated citations are created. | Boundary / Invariant |

---

### Category B: Structured Refinement Pipeline (`DRAFT → CRITIC → ALTERNATIVES → EVIDENCE CHECK → FINAL`)
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-REFINE-01** | Happy-Path 5-Stage Refinement | Initial draft proposition with valid evidence candidates. | Executes `DRAFT` → `CRITIC` → `ALTERNATIVES` → `EVIDENCE_CHECK` → `FINAL` sequentially. Generates `RefinedConclusionRecord`. | Positive (Happy Path) |
| **TC-REFINE-02** | Flawed Draft Refinement | Draft proposition with circularity and weak assumptions. | Critic identifies flaws, `ALTERNATIVES` generates rectified hypothesis, `EVIDENCE_CHECK` validates evidence, `FINAL` outputs grounded conclusion. | Positive (Refinement) |
| **TC-REFINE-03** | Irreparable Draft Rejection | Candidate that fails evidence check with zero verifiable grounding. | Refinement pipeline completes with `RefinementStatus.REJECTED` or marked low confidence without fabricating verification. | Negative / Safe Failure |
| **TC-REFINE-04** | Intermediate CoT Isolation | Completed refinement session inspected via `to_durable_record()`. | Durable record contains summary, confidence, evidence references, and unresolved questions; internal critic scratchpad and alternative reasoning drafts are stripped. | Positive (Privacy & Integrity) |
| **TC-REFINE-05** | Step-by-Step Transition Hooks & Telemetry | Refinement pipeline executed with step listener. | Telemetry accurately captures transition timestamps, step token counts, and stage status. | Positive (Observability) |

---

### Category C: Budget Guardrails & Circuit Breakers
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-BUDGET-01** | Max Refinement Iteration Ceiling | Configured `max_iterations = 2`. Candidate requires 4 refinement loops. | Refiner terminates after 2 iterations with `RefinementStatus.MAX_ITERATIONS_REACHED` and emits best-effort structured record. | Boundary / Safety Gate |
| **TC-BUDGET-02** | Cumulative Token Budget Ceiling | Configured `max_tokens = 2000`. Steps consume [800, 700, 600] tokens. | Refiner trips token circuit breaker immediately, stops generation, and marks status as `TOKEN_BUDGET_EXCEEDED`. | Boundary / Safety Gate |
| **TC-BUDGET-03** | Execution Timeout Circuit Breaker | Configured `timeout_seconds = 0.5`. Step simulation delayed by 1.0s. | Refiner aborts cleanly via timeout handler and status is `TIMEOUT`. | Boundary / Safety Gate |
| **TC-BUDGET-04** | Invalid Budget Input Parameters | Negative tokens or zero iterations in `RefinementConfig`. | Pydantic validation rejects with `ValidationError`. | Negative (Input Validation) |

---

## 3. Automation Execution Matrix & Target Coverage
- **Unit Test Files:** `tests/unit/test_self_critic.py`, `tests/unit/test_refinement.py`
- **Target Line Coverage:** $\ge 90\%$ across `src/nova/metacognition/self_critic.py` and `src/nova/metacognition/refinement.py`
- **Target Pass Rate:** 100% Green (0 failures, 0 regressions across entire test suite)
