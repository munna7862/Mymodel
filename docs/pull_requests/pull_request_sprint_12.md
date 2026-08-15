# Pull Request: Sprint 12 — Training Dataset Curator, Provenance & Quality Gate (Phase 7)

## Branch: `feature/sprint-12-dataset-curator-and-quality-gate` $\rightarrow$ `main`

### Summary of Changes
Sprint 12 implements the conservative, versioned training data curation subsystem for Project NOVA (`src/nova/training/`), providing end-to-end dataset creation with immutable provenance, privacy scrubbing, near-duplicate detection, synthetic data mixture governance, and protected evaluation splits:

1. **Candidate Collection & Provenance (`candidate_collector.py`)**:
   - Ingests candidates strictly from eligible sources (`VERIFIED_CORRECTION`, `CONVERSATION`, `TOOL_TRACE`, `RESEARCH_SUMMARY`, `REASONING_CONCLUSION`, `SIMULATION_REFLECTION`).
   - Automatically strips raw, unparsed chain-of-thought (`<thought>...</thought>`) scratchpads to prevent internal monologue pollution.
   - Computes deterministic SHA-256 lineage hash and tracks actor, timestamps, and applied transformations in `ProvenanceRecord`.
2. **Privacy, Security & Quality Gate (`quality_gate.py`)**:
   - Comprehensive high-entropy credential scanner and regex detector targeting OpenAI, Anthropic, AWS, and GitHub tokens, private keys, passwords, and PII (emails, SSNs, credit cards).
   - Provenance enforcement gate rejecting any candidate lacking verifiable lineage.
   - Multi-dimensional quality scoring engine evaluating length, lexical diversity, structural formatting, and epistemic backing.
   - Factuality policy rejecting contradicted claims or unverified claims carrying high confidence ($\ge 0.85$) without empirical evidence.
3. **Deduplication & Mixture Governor (`dataset.py`)**:
   - Character n-gram Jaccard / MinHash deduplicator pruning near-duplicates at configurable threshold (default `0.92`).
   - Global mixture governor enforcing a strict hard ceiling on synthetic data ($\le 20\%$) across the entire curated dataset.
4. **Protected Dataset Splits & Reproducible Manifests (`dataset.py`)**:
   - Deterministic 3-way partition (`train`, `validation`, `test`) using seeded cryptographic pseudo-randomization.
   - Protected evaluation split firewall (`is_protected=True`) isolating validation/test splits from training iterators.
   - Cryptographic `DatasetManifest` with per-sample SHA-256 hashes and composite dataset checksum.

---

### Verification & Quality Gate
- **Unit & Integration Suite:** 26/26 new test scenarios passed (`tests/unit/test_dataset_curator.py`).
- **Regression Suite:** 265 passed, 0 failed, 7 skipped across the complete project test suite.
- **Security Audit:** Zero vulnerabilities detected, privacy redaction and split isolation verified (`docs/security/security_audit_sprint_12.md`).
- **Product Owner Review:** Approved and signed off for release (`docs/product/po_acceptance_review_sprint_12.md`).

---

### Multi-Persona Sign-Off Matrix
- [x] **Scrum Master**: Sprint planning & task breakdown verified.
- [x] **SDET Architect**: Pre-dev test cases catalog & 100% green test suite.
- [x] **Dev Architect / Senior SDE**: Modular architecture & strict type safety.
- [x] **Security & AI Safety Officer**: OWASP & privacy/leakage security sign-off.
- [x] **Product Owner**: User stories & acceptance criteria sign-off.
- [x] **DevOps Engineer**: Clean git commit history & PR artifact packaging.
