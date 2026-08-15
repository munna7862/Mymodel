# Test Cases Catalog — Sprint 10: Dream Reflection & Hypothesis Queue

## Document Metadata
- **Sprint:** Sprint 10 (Phase 5: Dream & Simulation Engine)
- **Author:** SDET Architect
- **Target Deliverables:** `src/nova/dreams/consolidator.py`, `src/nova/learning/hypothesis_queue.py`, `tests/unit/test_dream_reflection.py`, `tests/unit/test_hypothesis_queue.py`
- **Execution Target:** 100% Hermetic Unit & Integration Test Automation

---

## 1. Scope & Test Strategy Overview
The test strategy for Sprint 10 establishes rigorous, deterministic validation for dream reflection analysis, hypothesis consolidation, and verification queue routing:

1. **Dream Reflection & Pattern Consolidator (`consolidator.py`)**:
   - **Multi-Faceted Simulation Analysis:** Inspects completed simulation results for:
     - Novel behavioral patterns and counterfactual branch outcomes.
     - Unresolved questions arising from divergent simulation states.
     - Candidate explanations for observed phenomena.
   - **Bounded Hypothesis Synthesis:** Generates between 1 and 3 candidate hypotheses when informative.
   - **Strict Non-Forcing Policy:** When a simulation yields no useful insight, trivial loops, or empty state deltas, the consolidator MUST return zero hypotheses rather than hallucinating artificial claims.
   - **Mandatory Provenance Contract:** Every generated hypothesis MUST retain:
     - `dream_id` (origin dream lineage UUID).
     - `parent_memory_refs` (inherited parent memory IDs).
     - `status = "HYPOTHESIS"` (strictly non-verified).
     - Initial low confidence score (defaulting to baseline ~0.35).
     - `source_type = "SIMULATION"` / `SourceType.SIMULATION`.

2. **Hypothesis Verification Queue (`hypothesis_queue.py`)**:
   - **Deterministic Priority & FIFO Scheduling:** Enforces deterministic queue dispatching where items are sorted by priority (e.g., HIGH > MEDIUM > LOW) and FIFO arrival timestamp.
   - **Lifecycle State Machine:** Tracks items through deterministic states: `PENDING` $\rightarrow$ `IN_VERIFICATION` $\rightarrow$ `RESOLVED` / `REJECTED` / `EXPIRED`.
   - **Batch Dispatch & Filtering:** Supports bounded batch retrieval and query filtering by dream ID, status, priority, and date range.
   - **Capacity Guardrails & Thread/Async Safety:** Enforces maximum queue capacity limits and safe concurrent operations.

3. **Anti-Contamination & Verification Firewall Boundaries**:
   - **No Auto-VERIFIED Promotion:** Hypotheses originating from dreams MUST NOT be marked or promoted to `VERIFIED` merely by virtue of exiting a dream reflection. Independent evidence/verification is strictly mandatory.
   - **Factual Memory Separation:** Unverified hypotheses in the queue must not leak into standard factual memory retrieval.
   - **Schema & Invariant Enforcement:** Strict Pydantic validators preventing invalid status mutations or unauthenticated provenance overrides.

---

## 2. Test Cases Catalog

### Category A: Dream Reflection & Pattern Consolidator
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-REFL-01** | Informative Simulation Reflection Happy Path | `SimulationResult` with 3 diverse steps, state deltas, and exploratory premise. | Generates `DreamReflectionReport` with novel patterns, unresolved questions, and 1–3 `HypothesisCandidate` items. | Positive (Happy Path) |
| **TC-REFL-02** | Mandatory Dream Provenance Preservation | Simulation with `dream_id="drm-123"` and `parent_memory_refs=["mem-1", "mem-2"]`. | 100% generated hypotheses inherit `dream_id="drm-123"`, identical parent memory refs, and `source_type="simulation"`. | Positive (Lineage Contract) |
| **TC-REFL-03** | Strict Non-Forcing Logic on Empty/Trivial Simulation | Simulation result with empty steps, no state mutations, or trivial repetition. | Consolidator returns report with `0` hypotheses; `has_actionable_hypotheses == False`. | Boundary / Non-Forcing |
| **TC-REFL-04** | Hypothesis Generation Budget Ceiling (1–3 Cap) | Rich simulation configured with high novelty suggesting many possible conjectures. | Consolidator bounds output strictly to `max_hypotheses` (default 3); never exceeds configured ceiling. | Boundary / Capacity Gate |
| **TC-REFL-05** | Candidate Explanations for Unresolved Questions | Simulation containing ambiguous or branch-divergent steps. | Identifies unresolved questions and synthesizes candidate explanations with explicit uncertainty indicators. | Positive (Pattern Analysis) |
| **TC-REFL-06** | LLM Provider Failure Fallback | Consolidator invoked with failing/unavailable model provider. | Gracefully falls back to deterministic rule-based reflection synthesis without raising unhandled exceptions. | Negative / Resilience |
| **TC-REFL-07** | Low Initial Confidence Score Invariant | Any generated dream hypothesis inspected for confidence. | Confidence is strictly initialized to low baseline (e.g. $0.35 \pm 0.1$, $\le 0.50$); never initialized as high confidence. | Invariant / Safety Gate |

---

### Category B: Hypothesis Verification Queue & Lifecycle Management
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-HQUEUE-01** | Enqueue Hypothesis Happy Path | Valid `HypothesisCandidate` enqueued into `HypothesisQueue`. | Creates `QueueItem` with unique `item_id`, `status=QueueStatus.PENDING`, and accurate timestamp. | Positive (Happy Path) |
| **TC-HQUEUE-02** | Priority-Ranked Deterministic Dequeue | 3 items enqueued: Item A (LOW), Item B (HIGH), Item C (MEDIUM). | Dequeue returns Item B (HIGH), then Item C (MEDIUM), then Item A (LOW). | Positive (Deterministic Priority) |
| **TC-HQUEUE-03** | FIFO Tie-Breaking for Equal Priority | 3 items enqueued with equal MEDIUM priority at timestamps $T_1 < T_2 < T_3$. | Dequeue order strictly matches arrival order $T_1 \rightarrow T_2 \rightarrow T_3$. | Positive (FIFO Ordering) |
| **TC-HQUEUE-04** | Batch Dequeue & Worker Assignment | Queue containing 10 pending items; `dequeue_batch(batch_size=4)` requested. | Returns exactly 4 highest-priority items and marks their status as `IN_VERIFICATION` with assigned worker/lock. | Positive (Batch Routing) |
| **TC-HQUEUE-05** | Complete & Resolve Hypothesis | Queue item undergoing verification is resolved with verification result (evidence attached). | Status updates to `RESOLVED`; resolution metadata and timestamps recorded. | Positive (Lifecycle Transition) |
| **TC-HQUEUE-06** | Reject Uncorroborated Hypothesis | Queue item evaluated and refuted by verification pipeline. | Status updates to `REJECTED`; rejection reasoning stored without mutating factual knowledge. | Positive (Rejection Path) |
| **TC-HQUEUE-07** | Queue Filtering & Multi-Criteria Search | Queue with diverse items searched by `dream_id`, `status`, or `min_priority`. | Returns exact filtered subset matching query parameters. | Positive (Query & Filtering) |
| **TC-HQUEUE-08** | Queue Max Capacity Limit & Overflow Policy | Queue at max capacity ($N=1000$); enqueue requested. | Enforces overflow policy (e.g. raises `QueueCapacityExceededError` or drops lowest priority unpinned item). | Boundary / Overflow Guard |
| **TC-HQUEUE-09** | Expired Item Pruning / Sweeping | Items in queue past TTL / expiration threshold. | `prune_expired()` moves stale unverified hypotheses to `EXPIRED` status with audit log. | Positive (Lifecycle Pruning) |

---

### Category C: Anti-Contamination & Verification Firewall Boundaries
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-FIREWALL-01** | Prohibition of Auto-VERIFIED Promotion | Candidate hypothesis created from dream reflection routed through queue. | Item status remains `HYPOTHESIS` / `PENDING`; attempting to set initial status to `VERIFIED` raises validation error. | Invariant / Anti-Contamination |
| **TC-FIREWALL-02** | Factual Memory Store Isolation | Factual memory store queried for verified claims. | Unverified dream hypotheses in `HypothesisQueue` do not appear in factual memory queries. | Invariant / Storage Isolation |
| **TC-FIREWALL-03** | Rejection of Spoofed Provenance | Hypothesis payload submitted with missing `dream_id` or `is_simulation=False` claiming factual origin. | Validation rejects payload with `ValueError` or `ValidationError`. | Negative / Security Boundary |
| **TC-FIREWALL-04** | Concurrency Safety & Double Dequeue Prevention | Multiple concurrent workers invoking `dequeue()` simultaneously on single item. | Exactly one worker acquires the item; no double-dispatch or race condition occurs. | Boundary / Concurrency |
| **TC-FIREWALL-05** | Immutable Provenance Audit Trail | Hypothesis item state updated from `PENDING` to `IN_VERIFICATION` to `RESOLVED`. | Original `dream_id`, `parent_memory_refs`, and creation timestamps remain immutable throughout lifecycle. | Invariant / Lineage Integrity |

---

## 3. SDET Quality Gate Acceptance Criteria
- [ ] 100% test cases implemented in automated test suites (`test_dream_reflection.py`, `test_hypothesis_queue.py`).
- [ ] 0 skipped, 0 failing, 0 flaky tests.
- [ ] Full regression suite passes cleanly across all existing project tests.
- [ ] Formal Test Automation Quality Gate Review submitted with green execution log.
