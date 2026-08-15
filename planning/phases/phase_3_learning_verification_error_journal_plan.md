# Phase 3 Plan: Continuous Learning, Verification & Error Journal

## 1. Executive Objective
Equip NOVA with continuous experience extraction, automated truth-state verification (`OBSERVED`, `VERIFIED`, `HYPOTHESIS`, `SIMULATION`), contradiction detection, and a persistent Error Journal for root-cause analysis and self-correction.

---

## 2. Technical Architecture & Verification States
```text
           NEW INTERACTION / OBSERVATION
                        │
                        ▼
             EXPERIENCE EXTRACTOR
            (Extracts atomic claims)
                        │
                        ▼
             CONTRADICTION DETECTOR
      (Compares against existing SQLite memories)
           /                         \
    No Conflict                   Conflict Found
        │                               │
        ▼                               ▼
  TRUTH CLASSIFIER              ERROR JOURNAL ENTRY
 (Assigns Confidence & State)   (Root-cause, severity, prevention rule)
        │
  ┌─────┴─────────────────────────┐
  ▼                               ▼
VERIFIED / OBSERVED        HYPOTHESIS / SIMULATION
```

---

## 3. Scope & Deliverables
1. **Experience Extractor (`src/nova/learning/extractor.py`):**
   * Parses conversational turns into structured assertions with confidence scores (0.0 to 1.0) and source provenance.
2. **Knowledge State & Verification Engine (`src/nova/learning/verifier.py`):**
   * State classification: `OBSERVED`, `VERIFIED`, `PROBABLE`, `HYPOTHESIS`, `SIMULATION`, `CONTRADICTED`, `SUPERSEDED`.
3. **Contradiction Engine (`src/nova/learning/contradiction.py`):**
   * Detects semantic contradictions with past memories; triggers resolution or marks old memory as `SUPERSEDED`.
4. **Error Journal (`src/nova/metacognition/error_journal.py`):**
   * Stores errors: `{ id, question, wrong_answer, correct_answer, cause, severity, prevention_rule }`.
   * Error pattern clustering to generate prevention rules for future context prompts.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] User corrections automatically create structured Error Journal entries.
- [ ] Contradictory claims do not corrupt existing verified memory; older claims are marked `SUPERSEDED` or flagged for resolution.
- [ ] Confidence decay and verification gates prevent unverified hallucinations from entering long-term semantic storage.
- [ ] Full pytest suite verifying extraction, classification, contradiction handling, and error logging.
