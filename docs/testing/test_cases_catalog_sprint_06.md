# Test Cases Catalog — Sprint 06: Contradiction Engine & Error Journal

## Document Metadata
- **Sprint:** Sprint 06 (Phase 3: Learning & Verification)
- **Author:** SDET Architect
- **Target Deliverables:** `src/nova/learning/contradiction.py`, `src/nova/metacognition/error_journal.py`
- **Execution Target:** 100% Hermetic Unit & Integration Test Automation

---

## 1. Scope & Test Strategy Overview
The test strategy for Sprint 06 establishes rigorous validation for:
1. **Contradiction Detection Engine (`contradiction.py`)**:
   - Semantic conflict identification between existing memory claims and incoming candidate claims.
   - Dual-version historical preservation (immutability of past records, linked revisions, and complete audit trail).
   - Conflict resolution policies with proper transitions to `SUPERSEDED`, `CONTRADICTED`, or unresolved/hypothesis states without relying on confidence score alone.
2. **Persistent Error Journal & Prevention Rules (`error_journal.py`)**:
   - Structured error logging with mandatory fields (`id`, `question`/`context`, `wrong_answer`, `corrected_answer`, `cause`, `severity`, `evidence`, `prevention_rule`, `timestamps`, `resolution_status`).
   - Filtering, searching, and updating resolution lifecycles.
   - Contextual evaluation of prevention rules without mutating core verified memory records.

---

## 2. Test Cases Catalog

### Category A: Contradiction Detection & Semantic Conflict Matching
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-CONTR-01** | Direct Predicate-Object Incompatibility | Memory: `(Server, environment, production)`. New Claim: `(Server, environment, staging)`. | Contradiction detected (`ConflictType.INCOMPATIBLE_VALUE`). Both claims flagged with conflict. | Positive (Happy Path) |
| **TC-CONTR-02** | Polarity Inversion (Negation) | Memory: `(Paris, is_capital_of, France)`. New Claim: `(Paris, is_not_capital_of, France)`. | Contradiction detected (`ConflictType.DIRECT_NEGATION`). | Positive (Happy Path) |
| **TC-CONTR-03** | Compatible Multi-Property Claims | Memory: `(Python, created_by, Guido)`. New Claim: `(Python, paradigm, multi-paradigm)`. | No contradiction detected (`has_conflict=False`). Claims are orthogonal. | Positive (Happy Path) |
| **TC-CONTR-04** | Equivalent / Duplicate Claim | Memory: `(Nova, role, AI Assistant)`. New Claim: `(Nova, role, AI Assistant)`. | No contradiction; identified as identical/duplicate or corroboration. | Positive (Happy Path) |
| **TC-CONTR-05** | Case-Insensitive & Normalized Matching | Memory: `(DATABASE_PORT, value, "5432")`. New Claim: `(database_port, value, "3306")`. | Normalization matches subject/predicate, flags conflict on object. | Boundary / Edge Case |
| **TC-CONTR-06** | Empty / Missing Fields | Malformed claim with empty subject or predicate. | Raises Pydantic `ValidationError` at boundary. | Negative (Error Handling) |

---

### Category B: History Preservation & Conflict Resolution State Machine
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-HIST-01** | Dual-Version History Preservation | Conflict between Claim A (`VERIFIED`) and Claim B (`USER_CORRECTION`). | Prior Claim A is updated to `SUPERSEDED` with `superseded_by=Claim B.id`; Claim B marked `VERIFIED` with `supersedes=Claim A.id`. Neither claim deleted. | Positive (Happy Path) |
| **TC-HIST-02** | Unverified Model Claim vs Verified Memory | Memory: `(Earth, shape, oblate_spheroid)` (`VERIFIED`). Model Claim: `(Earth, shape, flat)` (`confidence=0.99`, `MODEL_OUTPUT`). | Memory remains `VERIFIED`. Incoming claim marked `CONTRADICTED` or rejected. Confidence alone does NOT override verified truth. | Positive / Security Guardrail |
| **TC-HIST-03** | Unresolved Symmetrical Dispute | Two competing unverified claims from external sources without authoritative grounding. | Both claims marked `CONTRADICTED` or provisional with unresolved dispute status; neither elevated to `VERIFIED`. | Positive (Happy Path) |
| **TC-HIST-04** | Revision Chain Traversal | 3 successive updates to a configuration value (`v1 -> v2 -> v3`). | Complete immutable chain preserved: `v1 (SUPERSEDED)` $\rightarrow$ `v2 (SUPERSEDED)` $\rightarrow$ `v3 (VERIFIED)`. | Boundary / History Audit |
| **TC-HIST-05** | Direct Mutation Rejection | Attempting to update a claim's subject or predicate directly in place without creating a revision. | Immutability guardrail ensures revisions maintain immutable historical IDs and timestamps. | Negative (Safety) |

---

### Category C: Error Journal Storage & Schemas
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-JOURN-01** | Create Structured Error Journal Entry | Valid payload with `context`, `wrong_answer`, `corrected_answer`, `cause`, `severity`, `evidence`, `prevention_rule`. | Entry successfully saved with unique UUID, `UNRESOLVED` status, and UTC timestamp. | Positive (Happy Path) |
| **TC-JOURN-02** | Query & Filter Journal Entries | Store containing 10 entries across various severities (`LOW`, `HIGH`, `CRITICAL`) and causes. | Query by `severity=HIGH` or `cause=REASONING_FLAW` returns exact filtered subset. | Positive (Happy Path) |
| **TC-JOURN-03** | Lifecycle Resolution Transition | Entry in `UNRESOLVED` status updated to `RESOLVED` with resolution notes. | Status changes to `RESOLVED`, `resolved_at` timestamp populated, history tracked. | Positive (Happy Path) |
| **TC-JOURN-04** | File Persistence & Reload | Add entries to `ErrorJournalStore`, save to disk, create new store instance pointing to same file. | All entries, timestamps, and prevention rules accurately deserialized without loss. | Integration / Persistence |
| **TC-JOURN-05** | Missing Mandatory Fields | Payload missing `wrong_answer` or `corrected_answer` or `cause`. | Pydantic validation rejects with explicit field error. | Negative (Error Handling) |
| **TC-JOURN-06** | Corrupted / Malformed Disk Store | Journal JSON file with truncated or invalid JSON syntax. | Graceful error handling or backup recovery without silent process crash. | Negative (Resilience) |

---

### Category D: Contextual Prevention Rules (Non-Mutating Evaluation)
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-PREV-01** | Prevention Rule Evaluation Match | Prevention rule: `When calculating VAT, do not assume 20% globally`. Prompt context: `Calculate VAT for Germany`. | Rule triggers warning/guidance in generation context. Verified memory remains unmutated. | Positive (Happy Path) |
| **TC-PREV-02** | Inactive / Unmatched Context | Prevention rule for SQL generation applied to Python refactoring prompt. | Rule does not trigger; zero false positive injection. | Positive (Happy Path) |
| **TC-PREV-03** | Test Prevention Rule in Sandbox | Evaluate draft prevention rule against test questions. | Returns rule match diagnostics without touching production journal or memory store. | Positive (Happy Path) |
| **TC-PREV-04** | Rule Weight / Scope Boundaries | Multiple matching prevention rules with differing severities. | Higher severity rules prioritized; contextual guidance formatted cleanly. | Boundary / Edge Case |

---

## 3. Test Automation Quality Gate Criteria
1. 100% green pass rate across `tests/unit/test_contradiction.py`, `tests/unit/test_error_journal.py`, and existing regression suites.
2. Complete hermetic execution without network dependencies.
3. Strict Pydantic type validation on all domain boundaries.
