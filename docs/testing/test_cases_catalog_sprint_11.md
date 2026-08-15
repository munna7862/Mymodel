# Test Cases Catalog — Sprint 11: Sequential Cognitive Roles

## Document Metadata
- **Sprint:** Sprint 11 (Phase 6: Multi-Agent Cognitive Roles)
- **Author:** SDET Architect
- **Target Deliverables:** 
  - `src/nova/agents/schemas.py`
  - `src/nova/agents/researcher.py`
  - `src/nova/agents/critic.py`
  - `src/nova/agents/simulator.py`
  - `src/nova/agents/verifier.py`
  - `src/nova/agents/coordinator.py`
  - `src/nova/agents/__init__.py`
  - `tests/unit/test_multi_agent_roles.py`
- **Execution Target:** 100% Hermetic Unit & Integration Test Automation

---

## 1. Scope & Test Strategy Overview
The test strategy for Sprint 11 establishes rigorous, deterministic validation for sequential role-conditioned cognitive roles executing on a single local model with structured compact handoffs and strict resource governance:

1. **Role Contracts & Behavioral Isolation (`researcher.py`, `critic.py`, `simulator.py`, `verifier.py`)**:
   - **Researcher:** Decomposes target problem/claim, interfaces with abstract `EvidenceProvider` protocol (decoupled from Phase 12 web search), retrieves relevant memory/facts, flags open questions, and structures `ResearchOutput`.
   - **Critic:** Dialectical analysis attacking explicit and implicit assumptions, identifying counterexamples, computing vulnerability scores ($0.0 - 1.0$), and proposing alternative formulations (`CriticOutput`).
   - **Simulator:** Bounded counterfactual consequence exploration, exploring hypothetical branching scenarios, state perturbation testing, and computing divergence scores (`SimulationOutput`).
   - **Verifier:** Multi-perspective synthesis reconciling researcher evidence, critic challenges, and simulation branches; computes corroboration score and assigns strict `VerificationState`.

2. **Structured Compact Handoffs (`schemas.py`)**:
   - **Compact Payload Exchange:** Roles MUST NOT pass entire unbounded raw prompt/response transcripts.
   - **`CognitiveHandoff` Schema:** Enforces standard compact transfer object containing:
     `claim`, `evidence_refs`, `critic_notes`, `alternatives`, `simulation_results`, `confidence`, `current_stage`, `metadata`.
   - **Context Growth Boundary:** Context token growth across sequential stages is strictly bounded ($O(1)$ compaction per stage).

3. **Single-Model Resource Control & Concurrency Locking (`coordinator.py`)**:
   - **Sequential Model Lock:** Guarantees that only ONE model execution is active at a time via async mutex / semaphore lock.
   - **Hardware Envelope & GPU Telemetry:** Captures and logs GPU/VRAM telemetry metrics against Phase 0/8 hardware envelope.
   - **Circuit Breakers & Timeouts:** Enforces wall-clock execution timeouts, maximum cycle limits, and token budgets.

4. **Anti-Consensus Firewall & Verification Guardrails**:
   - **No Unsupported Consensus:** When Critic and Simulator agree with Researcher, but zero ground-truth evidence corroborates the claim, Verifier CANNOT assign `VERIFIED` (must assign `HYPOTHESIS` or `UNVERIFIED`).
   - **Contradiction Detection:** Strong counterexamples or high critic vulnerability scores prevent `VERIFIED` status without explicit refutation.

---

## 2. Test Cases Catalog

### Category A: Individual Role Contracts & Schema Validation
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-ROLE-01** | Researcher Role Happy Path | Claim with available evidence in `EvidenceProvider`. | Produces `ResearchOutput` with identified evidence items, citation refs, open questions, and confidence score. | Positive (Happy Path) |
| **TC-ROLE-02** | Researcher Abstract Evidence Provider Fallback | Evidence provider returns empty or fails gracefully. | Researcher produces `ResearchOutput` with zero false citations, flags open questions, and lowers confidence. | Boundary / Fallback |
| **TC-ROLE-03** | Critic Role Assumption Attack & Counterexamples | Input handoff with strong claim and assumptions. | Produces `CriticOutput` with list of attacked assumptions, concrete counterexamples, vulnerability score $> 0.0$, and alternative hypotheses. | Positive (Happy Path) |
| **TC-ROLE-04** | Critic Role Robust Claim Evaluation | Input handoff with well-corroborated, factual claim. | Produces low vulnerability score ($\le 0.2$), notes robustness, and records minimal counterexamples. | Positive (Robust Path) |
| **TC-ROLE-05** | Simulator Role Bounded Counterfactual Branching | Input handoff with hypothetical premise and max depth $N=3$. | Produces `SimulationOutput` with $\le 3$ bounded step transitions, branching scenarios, and divergence score. | Positive (Happy Path) |
| **TC-ROLE-06** | Simulator Non-Explosive Bound Gate | Simulator invoked with high-divergence state. | Strictly respects maximum simulation step limit; avoids infinite branching or recursion loops. | Boundary / Capacity Gate |
| **TC-ROLE-07** | Verifier Role Strong Corroboration Synthesis | Handoff with solid evidence, low critic vulnerability, and stable simulation. | Assigns `VerificationState.VERIFIED`, high confidence ($\ge 0.8$), and complete synthesis summary. | Positive (Happy Path) |
| **TC-ROLE-08** | Verifier Role Refutation on Critical Counterexamples | Handoff with severe counterexample and high critic vulnerability ($\ge 0.8$). | Assigns `VerificationState.CONTRADICTED` or `REFUTED`, low confidence, and flags critical flaws. | Positive (Refutation) |

---

### Category B: Structured Compact Handoffs & Anti-Bloat Invariants
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-HANDOFF-01** | Full 4-Stage Sequential Handoff Progression | Initial seed claim processed sequentially: Researcher $\rightarrow$ Critic $\rightarrow$ Simulator $\rightarrow$ Verifier. | Handoff object progressively accumulates stage outputs while maintaining compact representation. | Positive (Pipeline Flow) |
| **TC-HANDOFF-02** | Context Growth Boundedness ($O(1)$ per stage) | Deep multi-stage execution with detailed intermediate thoughts. | Compact handoff payload size remains strictly bounded; raw role scratchpads are pruned/compacted. | Invariant / Anti-Bloat |
| **TC-HANDOFF-03** | Schema Type Safety & Pydantic Validation | Handoff payload with missing required fields or invalid confidence bounds ($> 1.0$ or $< 0.0$). | Schema rejects payload with `ValidationError`. | Negative / Type Safety |
| **TC-HANDOFF-04** | Immutability of Claim Identification & Provenance | Handoff transitions through all 4 roles. | `claim_id`, `original_claim`, and initial creation timestamps remain unchanged across transitions. | Invariant / Lineage Integrity |

---

### Category C: Resource Control, Concurrency & GPU Telemetry
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-RES-01** | Single Model Sequential Execution Lock | Coordinator invoked with sequential pipeline execution. | Concurrency lock guarantees exactly ONE role executes inference at any point in time (0 concurrent overlap). | Invariant / Resource Control |
| **TC-RES-02** | GPU & VRAM Telemetry Recording | Pipeline execution with telemetry enabled. | Final result contains `RoleExecutionTelemetry` with per-stage execution durations, token counts, and GPU memory usage. | Positive (Telemetry Audit) |
| **TC-RES-03** | Wall-Clock Timeout Circuit Breaker | Pipeline configured with `timeout_seconds = 0.5s` and slow role execution. | Coordinator terminates gracefully with `TimeoutError` or early fallback without hanging. | Boundary / Circuit Breaker |
| **TC-RES-04** | Stage Failure Resilience & Graceful Degradation | Researcher or Critic raises unhandled error. | Coordinator catches error, marks stage status as `FAILED`, and continues or exits with clean structured error. | Negative / Resilience |

---

### Category D: Anti-Consensus Firewall & Epistemic Boundaries
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-FIREWALL-01** | Unsupported Consensus Firewall | All 4 roles agree on plausible-sounding claim, but `evidence_refs` is empty and no ground truth exists. | Verifier CANNOT output `VerificationState.VERIFIED`; strictly outputs `HYPOTHESIS` or `UNVERIFIED`. | Invariant / Epistemic Safety |
| **TC-FIREWALL-02** | Simulation Non-Contamination Invariant | Simulation results contain hypothetical entity "UnicornX". | Hypothetical entity is marked `is_counterfactual=True` and cannot be asserted as factual evidence. | Invariant / Fact Separation |
| **TC-FIREWALL-03** | Dialectical Weighting Over Role Harmony | Critic flags high vulnerability ($0.85$); Verifier synthesis strictly accounts for critic objections. | Corroboration score is penalized; verifier assigns non-verified status despite researcher confidence. | Positive (Dialectical Weight) |

---

## 3. SDET Quality Gate Acceptance Criteria
- [ ] 100% test cases implemented in automated test suite `tests/unit/test_multi_agent_roles.py`.
- [ ] 0 skipped, 0 failing, 0 flaky tests.
- [ ] Full regression suite passes cleanly across all existing project tests ($\ge 220$ baseline + new tests).
- [ ] Formal Test Automation Quality Gate Review submitted with green execution log.
