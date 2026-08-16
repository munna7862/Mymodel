# Sprint 22: Web Q&A Dataset Synthesis, 4-bit QLoRA Web Fine-Tuning & Universal Verification

## Sprint Metadata
- **Phase:** Phase 14 (Internet & Web Ingestion Training Pipeline)
- **Sprint Goal:** Convert indexed web knowledge into high-quality instruction-tuning pairs using local LLM synthesis, govern dataset mixtures, train 4-bit QLoRA candidate models on RTX 3050 GPU, and provide unified CLI web training workflows.

---

## User Stories & Acceptance Criteria

### Story 22.1: Local Instruction-Tuning Q&A Synthesizer
- **Description:** Implement an automated prompt-completion generator that extracts factual Q&A pairs from ingested web knowledge chunks using the local Dolphin 3B model.
- **Acceptance Criteria:**
  - `InstructionPairSynthesizer` takes web semantic chunks and generates diverse, high-value Q&A pairs in ChatML format (`<|im_start|>user...<|im_end|><|im_start|>assistant...<|im_end|>`).
  - Implements multi-perspective questions (conceptual explanations, code examples, edge-case analysis, synthesis).
  - Validates factual alignment to ensure answers do not hallucinate outside the source chunk context.

### Story 22.2: Web Dataset Curator, Deduplicator & Mixture Governor
- **Description:** Assemble, deduplicate, and balance web-derived instruction samples alongside organic user memories.
- **Acceptance Criteria:**
  - `WebDatasetCurator` filters synthetic samples based on length, complexity, and information entropy.
  - Enforces `MixtureGovernor` rules: balances web-derived samples (up to 40%) with organic user memories (60%) to prevent base model regression.
  - Produces versioned `data/training/web_curated_dataset.json` with cryptographic manifest hash.

### Story 22.3: 4-bit QLoRA Web Fine-Tuning & Quality Gate
- **Description:** Execute resource-governed 4-bit QLoRA training on curated web datasets within 6GB VRAM guardrails.
- **Acceptance Criteria:**
  - Trains candidate LoRA adapter on RTX 3050 (< 4.0 GB peak VRAM).
  - Automates evaluation against `EvaluationBenchmarkSuite` ensuring zero regression in reasoning and safety.
  - Registers candidate adapter in `CandidateAdapterRegistry` with status tracking.

### Story 22.4: Unified CLI Commands & Universal Exporter Integration
- **Description:** Expose end-to-end web training and model export workflows via simple CLI subcommands.
- **Acceptance Criteria:**
  - `nova web train --source <url_or_topic> --max-steps 25` executes the entire pipeline (ingest -> synthesize -> curate -> train -> export).
  - `nova web list` displays all indexed web sources and their curation statuses.
  - Automatic export to Ollama `Modelfile` and Hugging Face deployment bundles in `models/exported/`.

---

## Definition of Done (DoD)
- [ ] Pre-Development Test Cases Catalog committed to `docs/testing/test_cases_catalog_sprint_22.md`.
- [ ] Production implementation adhering to `dev-coding-standards` and strict type safety.
- [ ] Security audit verifying sandbox permissions, training memory bounds, and thermal limits.
- [ ] 100% green test pass rate on unit and integration test suites without regressions.
- [ ] Quadruple-review sign-offs completed (SDET, Dev Architect, Security Officer, Product Owner).
- [ ] Documentation, API contracts, and PR artifact committed.
