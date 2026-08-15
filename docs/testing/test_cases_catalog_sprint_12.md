# Test Cases Catalog — Sprint 12: Training Dataset Curator, Provenance & Quality Gate

## Document Metadata
- **Sprint:** Sprint 12 (Phase 7: Training Dataset Curation & Gate)
- **Author:** SDET Architect
- **Target Deliverables:**
  - `src/nova/training/candidate_collector.py`
  - `src/nova/training/quality_gate.py`
  - `src/nova/training/dataset.py`
  - `src/nova/training/__init__.py`
  - `tests/unit/test_dataset_curator.py`
- **Execution Target:** 100% Hermetic Unit & Integration Test Automation

---

## 1. Scope & Test Strategy Overview
The test strategy for Sprint 12 validates the conservative, versioned training data curation pipeline. The system enforces strict provenance tracking, privacy and secret filtering, near-duplicate detection, synthetic data mixture caps, and protected evaluation splits:

1. **Candidate Collection & Provenance (`candidate_collector.py`)**:
   - **Eligible Sources Only:** Verifies that candidate samples are accepted only from verified corrections, high-quality conversations, validated tool traces, research summaries with provenance, structured reasoning conclusions, and explicitly labeled simulation reflections.
   - **Raw Chain-of-Thought (CoT) Ban:** Unvetted, raw, or hidden chain-of-thought scratchpads must be filtered, sanitized, or rejected to avoid training dataset pollution.
   - **Immutable Provenance Records:** Every candidate sample must include a comprehensive `ProvenanceRecord` detailing `source_type`, `source_id`, `actor`, `created_at`, `lineage_hash`, and transformation history.

2. **Privacy, Security & Quality Gate (`quality_gate.py`)**:
   - **Secret & PII Redaction:** High-entropy credential scanning, API key pattern matching (OpenAI, Anthropic, AWS, GitHub tokens), password removal, JWT/Bearer token filtering, and PII masking.
   - **Mandatory Provenance Check:** Samples lacking valid provenance or having corrupted metadata are rejected unconditionally.
   - **Multi-Factor Quality Scoring:** Assesses linguistic coherence, structure, formatting validity, and substantive claim completeness.
   - **Factuality & Verification Policy:** Reject unsupported, uncorroborated, or unresolved claims. A high confidence score ($\ge 0.85$) alone is NOT sufficient if verification state is `UNKNOWN`, `HYPOTHESIS`, `CONTRADICTED`, or if verifiable evidence references are absent.

3. **Deduplication & Mixture Governor (`dataset.py`)**:
   - **Near-Duplicate Detection:** Uses configurable similarity threshold (default `0.92`) across token n-grams / MinHash / character n-grams to prune redundant samples.
   - **Global Synthetic Data Hard Cap ($<= 20\%$):** Enforces a strict ceiling on synthetic data across the whole dataset, ensuring non-synthetic data makes up at least $80\%$ of the mixture.
   - **Domain Mixture Distribution:** Regulates balance across domain categories (e.g. corrections, conversation, tools, reasoning).

4. **Protected Dataset Splits & Reproducible Manifests (`dataset.py`)**:
   - **Deterministic Partitioning:** Cryptographic seeded splitting into `train`, `validation`, and `test` partitions.
   - **Evaluation Set Protection:** Marks `validation` and `test` splits as protected (`is_protected=True`) and enforces guardrails preventing protected samples from entering training data feeds.
   - **Cryptographic Manifests:** Generates schema-versioned manifests with per-sample SHA-256 hashes and composite dataset checksums for bit-exact reproducibility.

---

## 2. Test Cases Catalog

### Category A: Candidate Collection & Provenance Verification
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-COLLECT-01** | Verified Correction Ingestion | Correction payload with user feedback and valid provenance. | Accepted as `CandidateSample` with `source_type=USER_CORRECTION` and complete provenance. | Positive (Happy Path) |
| **TC-COLLECT-02** | Validated Tool Trace Ingestion | Tool execution trace with tool name, arguments, output, and exit code 0. | Accepted as `CandidateSample` with `source_type=LOCAL_TOOL` and execution metadata. | Positive (Happy Path) |
| **TC-COLLECT-03** | Structured Reasoning Conclusion Ingestion | Structured claim with reasoning conclusion and evidence references. | Accepted as `CandidateSample` with `source_type=MODEL_OUTPUT` and structured fields. | Positive (Happy Path) |
| **TC-COLLECT-04** | Simulation Reflection with Explicit Label | Simulation reflection marked with `is_simulation=True`. | Accepted with explicit simulation labeling and metadata tag. | Positive (Labeled Sim) |
| **TC-COLLECT-05** | Simulation Reflection Lacking Explicit Label | Simulation reflection submitted without `is_simulation=True`. | Rejected by collector with validation error or flagged as unlabeled simulation. | Negative (Integrity Gate) |
| **TC-COLLECT-06** | Raw Chain-of-Thought (CoT) Stripping / Rejection | Candidate containing raw unvetted CoT scratchpad tags (`<thought>...</thought>`). | Collector strips raw scratchpad or rejects sample when raw CoT is unparsed. | Invariant / Hygiene |
| **TC-COLLECT-07** | Ineligible Source Type Rejection | Ingestion attempt from undefined or untrusted source. | Collector rejects candidate with explicit error. | Negative (Source Gate) |
| **TC-COLLECT-08** | Provenance Record Immutability & Hash Lineage | Ingested candidate sample. | `provenance.lineage_hash` is deterministically computed from payload and provenance fields. | Invariant / Provenance |

---

### Category B: Privacy & Quality Gate
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-GATE-01** | Secret & API Key Redaction | Text containing OpenAI key (`sk-abc12345...`), AWS key (`AKIAIOSFODNN7EXAMPLE`), or Bearer token. | Redacted / scrubbed or rejected by `QualityGate` with security alert. | Security / PII Gate |
| **TC-GATE-02** | PII Detection (Email, Phone, SSN) | Text containing email (`user@domain.com`) or sensitive personal identifiers. | PII is scrubbed/masked to `[REDACTED_EMAIL]` or rejected based on policy. | Security / Privacy |
| **TC-GATE-03** | Missing Provenance Rejection | Candidate sample with `provenance=None` or empty `source_id`. | Quality Gate rejects candidate with `PROVENANCE_MISSING` failure code. | Negative (Provenance) |
| **TC-GATE-04** | Quality Scoring Happy Path | Clean, grammatically sound, well-structured multi-turn sample. | Passes gate with `quality_score >= 0.70` and `passed=True`. | Positive (Quality Gate) |
| **TC-GATE-05** | Low Quality / Gibberish Rejection | Truncated, repetitive, or empty text. | Fails quality gate with `quality_score < 0.70` and detailed failure reasons. | Negative (Quality Gate) |
| **TC-GATE-06** | High Confidence with UNVERIFIED Claim Rejection | Sample asserting a factual claim with `confidence=0.95` but `state=UNKNOWN` and 0 evidence. | Rejected by quality gate: `confidence >= 0.85` alone is insufficient without verified evidence. | Invariant / Epistemic Safety |
| **TC-GATE-07** | High Confidence with CONTRADICTED Claim Rejection | Sample with `confidence=0.90` and `state=CONTRADICTED`. | Rejected unconditionally by factuality gate. | Invariant / Epistemic Safety |
| **TC-GATE-08** | Fully Verified Claim with Corroborated Evidence | Sample with `state=VERIFIED` and valid `EvidenceReference` list. | Passes factuality policy check successfully. | Positive (Verified Path) |

---

### Category C: Deduplication & Mixture Governor
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-DEDUP-01** | Exact Duplicate Detection | Two identical candidate samples. | Second sample identified as duplicate (`similarity = 1.0`) and pruned. | Positive (Deduplication) |
| **TC-DEDUP-02** | Near-Duplicate Detection at 0.92 Threshold | Two candidate samples with minor whitespace / punctuation variance ($similarity \ge 0.92$). | Near-duplicate detected and filtered out. | Positive (Near-Dedup) |
| **TC-DEDUP-03** | Distinct Samples Retention ($similarity < 0.92$) | Two distinct candidate samples discussing different topics ($similarity < 0.92$). | Both samples retained in the dataset. | Boundary (Dedup Gate) |
| **TC-DEDUP-04** | Configurable Similarity Threshold | Deduplicator configured with custom threshold `0.85`. | Applies custom threshold accurately. | Boundary (Configuration) |
| **TC-GOV-01** | Synthetic Data Hard Cap ($<= 20\%$) Compliance | Candidate pool with 10 synthetic samples and 90 organic samples ($10\% \le 20\%$). | All valid samples approved; synthetic ratio recorded at $10\%$. | Positive (Governor) |
| **TC-GOV-02** | Synthetic Data Hard Cap Overflow Enforcement | Candidate pool with 50 synthetic samples and 50 organic samples ($50\% > 20\%$). | Mixture governor caps synthetic intake to maximum $20\%$ of final dataset size (e.g. 12 synthetic for 50 organic). | Invariant / Hard Cap |
| **TC-GOV-03** | Global Cap vs Batch Cap Invariant | Multi-batch ingestion where individual batch has $30\%$ synthetic, but global pool maintains $\le 20\%$. | Mixture governor enforces cap across the entire global dataset rather than local batch. | Invariant / Global Scope |
| **TC-GOV-04** | Zero Organic Data Synthetic Rejection | Ingestion containing $100\%$ synthetic data with 0 organic data. | Synthetic samples rejected or bounded to 0 to prevent all-synthetic dataset creation. | Boundary / Edge Case |

---

### Category D: Protected Dataset Splits & Manifest Reproducibility
| Test ID | Test Scenario | Input / Precondition | Expected Output / Behavior | Path Type |
| :--- | :--- | :--- | :--- | :--- |
| **TC-SPLIT-01** | Deterministic 3-Way Split Partitioning | Curated dataset of 100 samples with ratio 80% train, 10% val, 10% test. | Deterministically partitioned into `train` (80), `validation` (10), `test` (10) without overlap. | Positive (Splitting) |
| **TC-SPLIT-02** | Evaluation Set Protection Guardrail | Attempt to load or query training data from a curated dataset. | Protected validation and test samples are strictly excluded from training iterator/feed (`is_protected=True`). | Invariant / Leakage Firewall |
| **TC-SPLIT-03** | Dataset Manifest Generation & Checksums | Complete curated dataset build. | Generates `DatasetManifest` with schema version, dataset ID, split counts, sample hashes, and overall dataset SHA-256 hash. | Positive (Manifest) |
| **TC-SPLIT-04** | Bit-Exact Reproducibility from Manifest | Re-running dataset build with same random seed and candidates. | Generates identical split partitions and identical composite SHA-256 hash. | Invariant / Reproducibility |
| **TC-SPLIT-05** | Manifest Export and Serialization | Exporting manifest to JSON/dict. | Clean, type-safe serialization conforming to API schema. | Positive (Serialization) |

---

## 3. SDET Quality Gate Acceptance Criteria
- [ ] 100% test cases implemented in automated test suite `tests/unit/test_dataset_curator.py`.
- [ ] 0 skipped, 0 failing, 0 flaky tests.
- [ ] Full regression suite passes cleanly across all existing project tests ($\ge 239$ baseline + new tests).
- [ ] Formal Test Automation Quality Gate Review submitted with 100% green execution report.
