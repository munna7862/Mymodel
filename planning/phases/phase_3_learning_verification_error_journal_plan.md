# Phase 3 Plan: Continuous Learning, Verification & Error Journal

## 1. Executive Objective

Create NOVA's experience-to-knowledge pipeline.

The system must distinguish between:

```text
observation
verified evidence
probable claim
hypothesis
simulation
unknown
contradiction
superseded knowledge
```

## 2. Critical Design Rule

The verifier must not pretend that the model can establish truth from its own generated text.

Verification sources are explicitly typed:

```text
USER_CORRECTION
INTERNAL_MEMORY
MODEL_KNOWLEDGE
LOCAL_TOOL
EXTERNAL_SOURCE
MULTI_AGENT_CONSENSUS
```

A claim with no evidence must remain uncertain.

## 3. Pipeline

```text
Interaction
  ↓
Atomic claim extraction
  ↓
Provenance
  ↓
Existing-memory comparison
  ↓
Contradiction detection
  ↓
Verification policy
  ↓
Knowledge state
  ↓
Memory / Error Journal
```

## 4. Confidence

Confidence is not truth.

Store separately:

```text
confidence
evidence_count
verification_state
source_reliability
```

This prevents a high-confidence model guess from being treated as a verified fact.

## 5. Contradiction Handling

Never silently replace an existing verified record.

Use:

```text
new claim
  ↓
contradiction detected
  ↓
resolution candidate
  ├── supersede old
  ├── retain both with uncertainty
  └── unresolved conflict
```

## 6. Error Journal

Store:

```text
error_id
question
wrong_output
corrected_output
cause
severity
source
evidence
prevention_rule
created_at
resolved_at
```

Cluster recurring errors into prevention candidates.

## 7. Sprint 5A

- claim extraction;
- provenance schema;
- confidence model;
- verification state machine.

## 8. Sprint 5B

- contradiction detection;
- resolution workflow;
- correction handling.

## 9. Sprint 6A

- Error Journal;
- root-cause categories;
- prevention rules.

## 10. Sprint 6B

- regression tests;
- verification reports;
- integration with memory.

## 11. Acceptance Gate

- [ ] User corrections create structured errors.
- [ ] Unverified claims cannot silently become verified semantic memories.
- [ ] Contradictions preserve history.
- [ ] Simulation claims remain isolated.
- [ ] Verification source is recorded.
- [ ] Error patterns can produce prevention candidates.
- [ ] 100% Phase 3 tests pass.
