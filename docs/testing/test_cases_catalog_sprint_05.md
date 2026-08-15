# Sprint 05: Pre-Development Test Cases Catalog
## Experience Extraction, Provenance & Verification State

- **Phase:** Phase 3 (Learning & Verification)
- **Sprint:** Sprint 05
- **Author:** SDET Architect
- **Status:** Draft / Active
- **Target Implementation Files:**
  - `src/nova/learning/schemas.py`
  - `src/nova/learning/extractor.py`
  - `src/nova/learning/state.py`
  - `src/nova/learning/verifier.py`
  - `src/nova/learning/__init__.py`

---

## 1. Test Architecture & Coverage Matrix

```text
+-----------------------------------------------------------------------------------+
|                            Sprint 05 Test Matrix                                  |
+--------------------------+--------------------------------+-----------------------+
| Subsystem                | Test Focus                     | Test Case IDs         |
+--------------------------+--------------------------------+-----------------------+
| Atomic Claim Extraction  | SPO Triples & Provenance       | TC-EXT-01 to 06       |
| Knowledge State Engine   | Decoupled States & Transitions | TC-KSE-01 to 05       |
| Verification Policy      | Anti-Self-Verification & Tools | TC-VER-01 to 08       |
| Simulation Quarantine    | Simulation Isolation Rules     | TC-SIM-01 to 04       |
| Edge Cases & Resilience  | Malformed Data & Noise Filter  | TC-EDG-01 to 05       |
+--------------------------+--------------------------------+-----------------------+
```

---

## 2. Test Cases Specification

### Suite 1: Atomic Claim Extraction & Provenance (TC-EXT)

#### TC-EXT-01: Standard Interaction Claim Extraction (Positive)
- **Given:** A valid user interaction utterance containing factual claims (e.g. "Python 3.12 was released in October 2023").
- **When:** `ExperienceExtractor.extract_claims()` is executed.
- **Then:** An `AtomicClaim` is extracted with:
  - `subject`: "Python 3.12"
  - `predicate`: "released_in"
  - `object`: "October 2023"
  - `provenance`: Complete `ProvenanceRecord` containing `source_type=SourceType.USER_INTERACTION`, `source_id`, `created_at`, `raw_text`.
  - `confidence`: Decoupled float score $[0.0, 1.0]$.
  - `state`: Initial default state `OBSERVED` or `HYPOTHESIS`.

#### TC-EXT-02: Mandatory Provenance Validation (Negative)
- **Given:** An attempt to instantiate an `AtomicClaim` without a `ProvenanceRecord` or with empty `source_id`/`source_type`.
- **When:** Schema validation is executed via Pydantic.
- **Then:** A `pydantic.ValidationError` is raised, preventing creation of claims without provenance linkage.

#### TC-EXT-03: Multi-Claim Utterance Extraction (Positive)
- **Given:** A compound interaction containing multiple discrete facts.
- **When:** `ExperienceExtractor.extract_claims()` is executed.
- **Then:** Multiple independent `AtomicClaim` objects are returned, each retaining explicit subject-predicate-object structure and identical root interaction provenance.

#### TC-EXT-04: Conversational Chitchat Filtering (Boundary)
- **Given:** Ephemeral conversational chatter (e.g. "Hello there!", "Thanks for your help", "Good morning").
- **When:** `ExperienceExtractor.extract_claims()` is executed with durable knowledge filtering enabled.
- **Then:** Zero claims are generated; returns an empty list, preventing conversational clutter in memory stores.

#### TC-EXT-05: Evidence References Linkage (Positive)
- **Given:** An interaction referencing specific context documents or tool outputs.
- **When:** `ExperienceExtractor.extract_claims()` is executed with evidence metadata.
- **Then:** `AtomicClaim.evidence` contains valid `EvidenceReference` objects with `evidence_id`, `evidence_type`, `snippet`, and `uri`.

---

### Suite 2: Knowledge State Classifier & Confidence Separation (TC-KSE)

#### TC-KSE-01: Full Knowledge State Enum Conformance (Positive)
- **Given:** System initialization.
- **When:** Inspecting `VerificationState` enum members.
- **Then:** The following 8 explicit states must exist:
  `OBSERVED`, `VERIFIED`, `PROBABLE`, `HYPOTHESIS`, `SIMULATION`, `UNKNOWN`, `CONTRADICTED`, `SUPERSEDED`.

#### TC-KSE-02: Strict Decoupling of Numeric Confidence from Verification State (Positive)
- **Given:** A model-generated hypothesis with high confidence (`confidence=0.99`).
- **When:** State classification is performed without external verification evidence.
- **Then:** The state remains `HYPOTHESIS` or `PROBABLE` and CANNOT be `VERIFIED` solely on the basis of high confidence.

#### TC-KSE-03: Low Confidence Verified Observation (Boundary)
- **Given:** A claim verified by direct local tool execution with low stochastic confidence (`confidence=0.45`).
- **When:** State classification is evaluated with tool evidence.
- **Then:** The state reflects `VERIFIED` while retaining `confidence=0.45`, confirming complete orthogonal decoupling of state from confidence score.

#### TC-KSE-04: State Serialization and Deserialization (Positive)
- **Given:** An `AtomicClaim` with state `CONTRADICTED` or `SUPERSEDED`.
- **When:** Serialized to JSON / dictionary and deserialized.
- **Then:** State and provenance retain exact types and values without truncation.

---

### Suite 3: Verification Policy Engine (TC-VER)

#### TC-VER-01: Anti-Self-Verification Policy (Negative)
- **Given:** A claim whose only source type is `MODEL_KNOWLEDGE` or `MODEL_OUTPUT`.
- **When:** `VerificationPolicyEngine.evaluate_verification(claim)` is called.
- **Then:** The claim is REJECTED for promotion to `VERIFIED`. Allowed states: `HYPOTHESIS`, `PROBABLE`, or `UNKNOWN`.

#### TC-VER-02: User Correction Grounding (Positive)
- **Given:** A claim accompanied by `EvidenceReference` with `source_type=SourceType.USER_CORRECTION`.
- **When:** `VerificationPolicyEngine.evaluate_verification(claim)` is called.
- **Then:** The claim is eligible for state promotion to `VERIFIED`.

#### TC-VER-03: Local Tool Execution Grounding (Positive)
- **Given:** A claim accompanied by verified tool execution output (`source_type=SourceType.LOCAL_TOOL`, e.g. python interpreter, test runner).
- **When:** `VerificationPolicyEngine.evaluate_verification(claim)` is called.
- **Then:** The claim is evaluated and transitioned to `VERIFIED`.

#### TC-VER-04: External Authoritative Source Grounding (Positive)
- **Given:** A claim with citation and cryptographic/URI hash matching `SourceType.EXTERNAL_SOURCE`.
- **When:** `VerificationPolicyEngine.evaluate_verification(claim)` is called.
- **Then:** The claim transitions to `VERIFIED`.

#### TC-VER-05: Multi-Agent Consensus Verification (Positive)
- **Given:** A claim verified through multi-agent cross-examination meeting the quorum threshold (`source_type=SourceType.MULTI_AGENT_CONSENSUS`).
- **When:** `VerificationPolicyEngine.evaluate_verification(claim)` is called.
- **Then:** The claim transitions to `VERIFIED`.

#### TC-VER-06: Unsupported Claim Fallback (Negative)
- **Given:** A claim with zero evidence references and source `UNKNOWN` or `MODEL_KNOWLEDGE`.
- **When:** `VerificationPolicyEngine.evaluate_verification(claim)` is called.
- **Then:** State is set to `UNKNOWN` or `HYPOTHESIS`.

---

### Suite 4: Simulation Memory Quarantine (TC-SIM)

#### TC-SIM-01: Simulation Claim Extraction Isolation (Positive)
- **Given:** An interaction occurring within a simulation run (`is_simulation=True`).
- **When:** `ExperienceExtractor.extract_claims()` is executed.
- **Then:** The claim is initialized with `VerificationState.SIMULATION` and `is_simulation=True`.

#### TC-SIM-02: Simulation Cannot Transition Directly to Verified (Negative)
- **Given:** A claim in state `VerificationState.SIMULATION`.
- **When:** High confidence or synthetic verification attempts are passed to `VerificationPolicyEngine`.
- **Then:** The claim is strictly quarantined in `SIMULATION` and cannot transition to `VERIFIED` without explicit empirical grounding outside simulation.

#### TC-SIM-03: Simulation Contradiction Safety (Positive)
- **Given:** A simulation claim that conflicts with an existing `VERIFIED` memory.
- **When:** State comparison is executed.
- **Then:** The verified memory remains unaffected and cannot be superseded by a simulation artifact.

---

### Suite 5: Edge Cases & Structural Resilience (TC-EDG)

#### TC-EDG-01: Unicode, Special Characters and Code Snippets in Predicates/Objects (Positive)
- **Given:** Claims containing code, math symbols, JSON, or multi-lingual unicode strings.
- **When:** Extracted and validated.
- **Then:** Extracted cleanly without corruption or loss of character integrity.

#### TC-EDG-02: Empty String / Whitespace Extraction Defense (Negative)
- **Given:** Input string consisting solely of spaces, tabs, or newlines.
- **When:** `ExperienceExtractor.extract_claims()` is executed.
- **Then:** Returns empty list `[]` without raising uncaught exceptions.

#### TC-EDG-03: Max Text Length Handling (Boundary)
- **Given:** Very long text input (> 100,000 characters).
- **When:** Extraction is requested with token bounds.
- **Then:** Processes within token budget limits and handles chunking cleanly.

---

## 3. SDET Quality Gate Acceptance Criteria
1. `tests/unit/test_experience_extraction.py` must implement all TC-EXT, TC-KSE, TC-VER, TC-SIM, and TC-EDG test suites.
2. 100% green pass rate with 0 failures and 0 regressions across existing suites (`tests/unit/test_model_*.py`, `tests/unit/test_sqlite_store.py`, `tests/unit/test_vector_retrieval.py`).
3. Local execution execution duration $\le 20$ seconds.
