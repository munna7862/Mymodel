# API Contracts — Sprint 08: Metacognition, Self-Criticism & Refinement

## Document Metadata
- **Sprint:** Sprint 08 (Phase 4: Autonomous Thought Engine)
- **Author:** Dev Architect & Senior SDE
- **Subsystem:** `nova.metacognition` (`self_critic.py`, `refinement.py`)
- **Status:** Approved / Active

---

## 1. Subsystem Overview
Sprint 08 introduces the **Self-Critic Auditor** and **Structured Refinement Pipeline**, providing Project NOVA with explicit epistemic rigor, fallacy detection, evidence validation, simulation boundary enforcement, and anti-leakage sanitization.

```mermaid
graph TD
    A[Seed / Candidate Draft] --> B[DRAFT Stage]
    B --> C[CRITIC Stage: SelfCritic.critique]
    C -->|Issues Detected / Confidence Below Threshold| D[ALTERNATIVES Stage: Rectify Flaws]
    C -->|Accepted & High Confidence| E[EVIDENCE CHECK Stage: Evidence Grounding]
    D --> E
    E --> F[FINAL Stage: Sanitized Synthesis]
    F --> G[RefinedConclusionRecord / to_durable_record]
```

---

## 2. Self-Critic Data Contracts & Interfaces

### 2.1 Enums & Data Structures

```python
class CritiqueCategory(str, Enum):
    UNSUPPORTED_ASSUMPTION = "unsupported_assumption"
    WEAK_EVIDENCE = "weak_evidence"
    CONTRADICTION = "contradiction"
    CIRCULARITY = "circularity"
    SIMULATION_LEAKAGE = "simulation_leakage"
    OVERCONFIDENCE = "overconfidence"
    COUNTERARGUMENT_DEFICIT = "counterargument_deficit"
    UNGROUNDED_PREMISE = "ungrounded_premise"

class CritiqueVerdict(str, Enum):
    ACCEPT = "accept"
    NEEDS_REVISION = "needs_revision"
    REJECT = "reject"
```

### 2.2 `CritiqueReport` Schema

| Field | Type | Description |
| :--- | :--- | :--- |
| `critique_id` | `str (UUID)` | Unique identifier for critique event. |
| `timestamp` | `datetime (UTC)` | Timestamp of critique evaluation. |
| `candidate_id` | `Optional[str]` | Optional ID of evaluated candidate. |
| `verdict` | `CritiqueVerdict` | Authoritative verdict (`ACCEPT`, `NEEDS_REVISION`, `REJECT`). |
| `initial_confidence` | `float [0.0, 1.0]` | Pre-critique candidate confidence. |
| `adjusted_confidence` | `float [0.0, 1.0]` | Post-critique confidence after penalty application. |
| `issues` | `List[CritiqueIssue]` | Discrete epistemic flaws, severity, and remediation tips. |
| `evidence_assessment` | `EvidenceAssessment` | Coverage, verification ratio, strength score, and missing citations. |
| `counterarguments` | `List[CounterargumentItem]` | Identified counter-claims and addressed status. |
| `circularity_detected` | `bool` | True if petitio principii / circular reasoning was detected. |
| `simulation_leakage_detected` | `bool` | True if unflagged simulation assertions leaked into factual conclusion. |
| `unsupported_assumptions_count` | `int` | Count of unsupported assumption flaws. |
| `critique_summary` | `str` | Synthesized human-readable audit summary. |
| `sanitized_notes` | `str` | Sanitized auditor notes (isolated from raw CoT). |

---

## 3. Refinement Pipeline Contracts & Interfaces

### 3.1 Pipeline Stages & Termination Statuses

```python
class RefinementStage(str, Enum):
    DRAFT = "draft"
    CRITIC = "critic"
    ALTERNATIVES = "alternatives"
    EVIDENCE_CHECK = "evidence_check"
    FINAL = "final"

class RefinementStatus(str, Enum):
    COMPLETED = "completed"
    REJECTED = "rejected"
    MAX_ITERATIONS_REACHED = "max_iterations_reached"
    TOKEN_BUDGET_EXCEEDED = "token_budget_exceeded"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    ERROR = "error"
```

### 3.2 `RefinedConclusionRecord` Schema

| Field | Type | Description |
| :--- | :--- | :--- |
| `record_id` | `str (UUID)` | Unique conclusion UUID. |
| `seed_question` | `str` | Original prompt or problem statement. |
| `final_conclusion` | `str` | Synthesized, audited conclusion. |
| `status` | `RefinementStatus` | Termination status. |
| `confidence` | `float [0.0, 1.0]` | Audited confidence rating. |
| `evidence_refs` | `List[ThoughtEvidenceRef]` | Supporting evidence citations. |
| `unresolved_questions` | `List[str]` | Identified boundary limitations or open questions. |
| `critique_verdict` | `CritiqueVerdict` | Final critique verdict. |
| `iterations_count` | `int` | Number of refinement cycles executed. |
| `total_tokens_used` | `int` | Cumulative token consumption. |
| `is_simulation` | `bool` | Simulation flag. |
| `simulation_context` | `Optional[str]` | Explicit simulation boundary tag if applicable. |
| `created_at` | `datetime (UTC)` | Creation timestamp. |

### 3.3 Durable State Sanitization Contract (`to_durable_record()`)
The `to_durable_record()` method converts the record into a clean dictionary, strictly stripping all intermediate thought steps, prompt templates, and raw scratchpads:
```python
record = refined_record.to_durable_record()
assert "scratchpad" not in record
assert "chain_of_thought" not in record
assert "evidence_refs" in record
assert "final_conclusion" in record
```
