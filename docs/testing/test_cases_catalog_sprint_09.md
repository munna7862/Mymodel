# Test Cases Catalog — Sprint 09: Dream Generator & Simulation Isolation

## Document Metadata
- **Sprint:** Sprint 09 (Phase 5: Dream & Simulation Engine)
- **Author:** SDET Architect
- **Target Deliverables:** `src/nova/dreams/generator.py`, `src/nova/dreams/simulator.py`, `src/nova/memory/isolation.py`, `tests/unit/test_dream_isolation.py`, `tests/unit/test_dream_generator.py`, `tests/unit/test_bounded_simulator.py`
- **Execution Target:** 100% Hermetic Unit & Integration Test Automation

---

## 1. Scope & Test Strategy Overview
The test strategy for Sprint 09 establishes rigorous, deterministic validation for counterfactual simulation generation and database-level isolation:

1. **Dream Scenario Generator (`generator.py`)**:
   - **Novelty-Seeded Generation:** Synthesizing bounded what-if scenarios from selected memory concepts (semantic, episodic) and randomized/curated novelty seeds.
   - **Generation Budget Ceiling:** Strict budget enforcement capped at `max_tokens <= 3000`. Exceeding token ceilings must trigger circuit breakers.
   - **Mandatory Simulation Metadata Contract:** 100% of generated dream records MUST carry:
     - `is_simulation = True` (boolean flag)
     - `status = "SIMULATION"` (or `DreamStatus.SIMULATION`)
     - `dream_id` (unique UUID string)
     - `parent_memory_refs` (list of parent memory IDs providing lineage/provenance).

2. **Bounded Simulator (`simulator.py`)**:
   - **Step & Time Bounds:** Controlled step-wise simulation execution with configurable maximum steps and timeout limits.
   - **State Isolation:** Counterfactual branches operate in transient simulation sandboxes that do not mutate persistent system state or core agent identity.
   - **Hypothesis Formulation Boundary:** Insight reflections produce candidate `HYPOTHESIS` items routed to Phase 3/6 verification queues; dreams NEVER write directly into verified factual memory.

3. **Memory Isolation Guardrails & Storage Protection (`isolation.py`)**:
   - **Database-Level Contamination Prevention:** Attempting to store or persist a simulation record directly with status `VERIFIED` or without explicit simulation tagging MUST be blocked and raise `SimulationContaminationError`.
   - **Default Factual Retrieval Exclusion:** Standard memory search and retrieval queries (`search()`, `retrieve_relevant()`, `hybrid_search()`) MUST exclude simulation records by default (`include_simulations = False`).
   - **Explicit Retrieval Opt-In:** Simulation records can only be retrieved when callers explicitly set `include_simulations = True`.
   - **Isolation Invariant:** Zero simulation leakage into durable factual beliefs.

---

## 2. Test Cases Catalog

### Category A: Dream Scenario Generator & Metadata Tagging
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-DREAM-01** | Bounded Scenario Generation Happy Path | Memory concepts `["quantum computing", "encryption"]`, novelty seed `"post-quantum lattices"`, token budget 3000. | Generates structured `DreamScenario` with prompt, premise, exploration goals, and token count $\le 3000$. | Positive (Happy Path) |
| **TC-DREAM-02** | Mandatory Metadata Integrity Check | Generated dream scenario inspected for required schema keys. | Validates `is_simulation == True`, `status == "SIMULATION"`, `dream_id` is a valid UUID, and `parent_memory_refs` matches input IDs. | Positive (Metadata Contract) |
| **TC-DREAM-03** | Token Budget Enforcement (`max_tokens = 3000`) | Scenario generation requested with prompt exceeding or reaching 3000 token limit. | Generator truncates/bounds generation within budget without runtime crash; flags `budget_exceeded` if constrained. | Boundary / Safety Gate |
| **TC-DREAM-04** | Missing Parent Memory Lineage Handling | Generation invoked with empty parent memory references. | Rejects or handles gracefully; warns/enforces minimal concept provenance before dreaming. | Negative / Error Handling |
| **TC-DREAM-05** | Multiple Novelty Seeds & Combinatorial Prompts | Multiple concepts and orthogonal novelty seeds provided. | Scenario generator successfully synthesizes cross-domain counterfactual exploration prompt. | Positive (Combinatorial) |

---

### Category B: Bounded Counterfactual Simulator
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-SIM-01** | Step-Bounded Simulation Run | `DreamScenario` passed to `BoundedSimulator` with `max_steps = 5`. | Executes up to 5 simulation steps, records state transitions, and halts cleanly with `SimulationResult`. | Positive (Happy Path) |
| **TC-SIM-02** | Simulation Timeout Circuit Breaker | Simulation configured with tight execution timeout (e.g. 100ms). | Simulator halts execution when timeout fires, returning partial execution summary with `TIMEOUT` status. | Boundary / Circuit Breaker |
| **TC-SIM-03** | Counterfactual State Sandbox Isolation | Simulation mutates hypothetical variables in simulation state. | Global memory store, active agent identity, and verified beliefs remain completely unchanged. | Positive (Sandbox Isolation) |
| **TC-SIM-04** | Hypothesis Extraction from Reflection | Simulation finishes with insights; reflection pipeline triggered. | Produces structured `HypothesisCandidate` records tagged with `source_type="simulation"` and lineage references. | Positive (Hypothesis Extraction) |
| **TC-SIM-05** | Direct Fact Injection Block | Simulator attempts to emit a direct `VERIFIED_FACT` rather than a hypothesis. | Bounded simulator rejects direct fact creation; forces all dream outputs through `HYPOTHESIS` routing. | Invariant / Safety Gate |

---

### Category C: Memory Isolation Guardrails & Storage Layer Protection
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-ISOL-01** | Rejection of Simulation Written as VERIFIED | Storage attempt of `SimulationRecord` with `status="VERIFIED"` or `verified=True`. | Storage layer / `SimulationIsolationValidator` blocks write and raises `SimulationContaminationError`. | Negative (Contamination Block) |
| **TC-ISOL-02** | Storage of Valid Simulation Record | `SimulationRecord` with `is_simulation=True`, `status="SIMULATION"`, `dream_id="...", `parent_memory_refs=[...]`. | Record stored cleanly with simulation isolation metadata preserved. | Positive (Storage Isolation) |
| **TC-ISOL-03** | Factual Retrieval Excludes Simulations by Default | Store containing 5 factual memories and 5 simulation records. Query executed with default `include_simulations=False`. | Returns only factual memories; 0 simulation records returned. | Positive (Default Factual Filter) |
| **TC-ISOL-04** | Explicit Opt-In Simulation Retrieval | Query executed with explicit parameter `include_simulations=True`. | Returns both factual and simulation records, each correctly marked with `is_simulation` flag. | Positive (Opt-In Retrieval) |
| **TC-ISOL-05** | Simulation-Only Retrieval Query | Query executed with `only_simulations=True` or dream filter. | Returns only isolated simulation records matching target dream_id or parent concepts. | Positive (Isolated Query) |
| **TC-ISOL-06** | Contamination Attempt via Direct Memory Update | Existing simulation record subjected to update attempting to flip `status="VERIFIED"` or `is_simulation=False`. | Update rejected with `SimulationContaminationError`; audit log record generated. | Invariant / Anti-Tamper |
| **TC-ISOL-07** | Vector Search Isolation | Vector search executed on embedding index containing embedded simulation records. | Embeddings with simulation tags are filtered out of semantic search unless explicitly requested. | Positive (Vector Index Isolation) |

---

## 3. SDET Quality Gate Acceptance Criteria
- [ ] 100% test cases implemented in automated test suites (`test_dream_isolation.py`, `test_dream_generator.py`, `test_bounded_simulator.py`).
- [ ] 0 skipped, 0 failing, 0 flaky tests.
- [ ] Complete database-level isolation verified across insert, update, retrieve, and vector search operations.
- [ ] Formal Test Automation Quality Gate Review submitted with green execution log.
