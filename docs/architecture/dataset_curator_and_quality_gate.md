# Architecture Design — Training Dataset Curator, Provenance & Quality Gate

## 1. System Overview
The Training Dataset Curator (`nova.training`) provides a secure, conservative, and versioned data pipeline that curates high-fidelity training examples from runtime agent interactions, verified supervisor corrections, tool traces, and structured reasoning.

```mermaid
graph TD
    A[Eligible Ingestion Sources] --> B[CandidateCollector]
    B -->|Strip Raw CoT + Attach Provenance| C[CandidateSample Pool]
    C --> D[QualityGate]
    D -->|Secrets & PII Redaction| D1[Privacy Filter]
    D -->|Provenance & Lineage Hash| D2[Provenance Check]
    D -->|Length + Lexical + Epistemic| D3[Multi-Factor Quality]
    D -->|Factuality & Corroboration| D4[Verification Policy]
    D --> E[Deduplicator]
    E -->|Near-Dedup Threshold 0.92| F[MixtureGovernor]
    F -->|Global Synthetic Cap <= 20%| G[Split Partitioner]
    G -->|Deterministic 80/10/10| H[CuratedDataset]
    H --> H1[Train Split]
    H --> H2[Protected Validation Split]
    H --> H3[Protected Test Split]
    H --> I[DatasetManifest & SHA-256 Checksums]
```

---

## 2. Core Architectural Pillars

### A. Source Eligibility & Raw Chain-of-Thought Stripping
- Only approved sources (`VERIFIED_CORRECTION`, `CONVERSATION`, `TOOL_TRACE`, `RESEARCH_SUMMARY`, `REASONING_CONCLUSION`, `SIMULATION_REFLECTION`) are ingested.
- Raw `<thought>` / `<cot>` scratchpads are strictly stripped prior to sample creation, preventing unvetted, messy reasoning scratchpads from polluting training corpora.

### B. Privacy & Verification Policy Enforcement
- High-entropy secret scanning and regex detectors scrub API keys, private tokens, passwords, and PII.
- Claims asserting high confidence ($\ge 0.85$) without verified evidence or `VERIFIED` state are rejected. Contradicted claims are rejected unconditionally.

### C. Near-Deduplication & Synthetic Mixture Governor
- Character n-gram Jaccard / MinHash similarity detection prunes near-duplicates above `0.92`.
- Global synthetic data hard cap ensures synthetic / simulation reflection samples cannot exceed $20\%$ of the complete dataset mixture.

### D. Protected Split Isolation & Bit-Exact Reproducibility
- Evaluation splits (`validation`, `test`) are flagged as protected (`is_protected=True`). `get_training_samples()` strictly encapsulates and isolates training data from evaluation partitions.
- Every dataset build produces an immutable `DatasetManifest` containing per-sample SHA-256 hashes and a composite dataset checksum.
