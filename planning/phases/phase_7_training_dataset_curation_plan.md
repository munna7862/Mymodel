# Phase 7 Plan: Training Dataset Curator & Provenance Gate

## 1. Executive Objective
Build the autonomous dataset curation engine that collects candidate training data from verified interactions, error corrections, and reasoning chains, applying strict deduplication, quality filtering, provenance tracking, and a synthetic data cap to prevent model collapse.

---

## 2. Technical Architecture & Data Pipeline
```text
  [Conversations] [Verified Errors] [Reasoning Chains] [Research Summaries]
                          │
                          ▼
               CANDIDATE DATA COLLECTOR
                          │
                          ▼
                   DUPLICATE FILTER
             (Embedding cosine similarity > 0.92)
                          │
                          ▼
                 QUALITY & FACT CHECK
             (Quality score >= 0.85, Verified == True)
                          │
                          ▼
                 SYNTHETIC DATA RATIO CAP
      (Synthetic data <= 20% of total training mixture)
                          │
                          ▼
            JSONL DATASET BUILDER & REGISTRY
                 (data/training/nova_vX.jsonl)
```

---

## 3. Scope & Deliverables
1. **Candidate Data Extractor (`src/nova/training/candidate_collector.py`):**
   * Gathers candidates with metadata: `{ source, confidence, verified, quality, created_at }`.
2. **Quality & Deduplication Gate (`src/nova/training/quality_gate.py`):**
   * Filters low-confidence turns, hallucinations, and repeated prompts.
3. **Data Mixture Governor (`src/nova/training/mixture_governor.py`):**
   * Configurable balance: 30% conversations, 20% reasoning, 15% error corrections, 10% tool traces, 10% research, 10% emotional reasoning, 5% simulation reflections.
   * Hard limit on purely synthetic self-generated content.
4. **Dataset Versioning & Schema (`src/nova/training/dataset.py`):**
   * Formats into ShareGPT / Alpaca JSONL for QLoRA training.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] Dataset generator exports clean JSONL matching Alpaca/ShareGPT format.
- [ ] Synthetic data cap strictly enforced (rejects dataset if synthetic content exceeds configured percentage).
- [ ] Duplicate check accurately drops near-identical training pairs.
- [ ] 100% test pass on data format validation, mixture distribution calculations, and provenance logging.
