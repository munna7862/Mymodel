# Sprint 22: Pre-Development Test Cases Catalog

## Document Metadata
- **Sprint:** Sprint 22 (Web Q&A Dataset Synthesis, 4-bit QLoRA Web Fine-Tuning & Universal Verification)
- **Phase:** Phase 14 (Internet & Web Ingestion Training Pipeline)
- **Author:** SDET Architect
- **Status:** APPROVED & LOCKED FOR IMPLEMENTATION

---

## 1. Test Architecture & Scope

This catalog specifies the test cases, validation contracts, and quality gates for Sprint 22 deliverables:
1. `src/nova/training/synthesis.py`: `InstructionPairSynthesizer`, `SynthesisConfig`, `QAPair`, `SynthesisPerspective`, ChatML formatting, and factual alignment validation.
2. `src/nova/training/web_curator.py`: `WebDatasetCurator`, `MixtureGovernor`, `CuratedWebDataset`, `CuratedSample`, complexity/entropy filtering, deduplication, and cryptographic manifest generation.
3. `src/nova/training/web_trainer.py`: `WebQLoRATrainingPipeline`, VRAM guardrail enforcement (< 4.0 GB peak VRAM), `EvaluationBenchmarkSuite` gating, and `CandidateAdapterRegistry` registration.
4. `src/nova/training/exporter.py` & `src/nova/cli/main.py`: `ModelExporter`, Ollama `Modelfile` generator, Hugging Face bundle packager, and CLI subcommands `nova web train` & `nova web list`.

---

## 2. Test Cases Specification

### Suite 22.1: Instruction-Tuning Q&A Synthesizer (`test_qa_synthesizer.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-22.1.01` | Positive | Synthesize Q&A pair from valid web chunk with conceptual perspective. | Generates `QAPair` with non-empty question, detailed answer, perspective="conceptual", and ChatML format. |
| `TC-22.1.02` | Positive | Synthesize multi-perspective Q&A pairs (conceptual, code/procedural, analytical, edge-case). | Returns distinct Q&A pairs covering all requested perspectives from rich technical source chunk. |
| `TC-22.1.03` | Positive | Format Q&A into valid ChatML standard template. | Generates string containing `<|im_start|>user\n{q}<|im_end|>\n<|im_start|>assistant\n{a}<|im_end|>`. |
| `TC-22.1.04` | Positive | Validate factual alignment between synthesized answer and source chunk. | Computes factual overlap score; returns `is_aligned=True` when answer entities/facts match source chunk. |
| `TC-22.1.05` | Negative | Reject hallucinated or unsupported synthesized answers. | Flags `is_aligned=False` and discards pairs whose content deviates from or contradicts source chunk. |
| `TC-22.1.06` | Negative | Handle model provider failure or timeout during synthesis gracefully. | Returns empty list or error result without raising unhandled exceptions or crashing pipeline. |
| `TC-22.1.07` | Boundary | Synthesize from short or minimal chunk (< 50 tokens). | Produces concise single Q&A pair or safely skips chunk if below minimum threshold. |
| `TC-22.1.08` | Boundary | Synthesize from large chunk (> 1024 tokens). | Truncates/windows cleanly to maximum prompt context without buffer overflow. |

---

### Suite 22.2: Web Dataset Curator & Mixture Governor (`test_web_curator.py`, `test_mixture_governor.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-22.2.01` | Positive | Curate synthetic pairs using length and Shannon entropy thresholds. | Discards trivial/repetitive samples; retains high-entropy, well-structured instruction pairs. |
| `TC-22.2.02` | Positive | Deduplicate identical or near-identical question pairs using similarity hash. | Drops duplicate pairs with Jaccard/embedding similarity > threshold; keeps highest-scoring instance. |
| `TC-22.2.03` | Positive | Mixture Governor balances web-derived samples (40%) and organic user memories (60%). | Output dataset strictly maintains the configured mixture ratio ($\le$ 40% web, $\ge$ 60% memory). |
| `TC-22.2.04` | Positive | Generate cryptographic manifest and versioned JSON dataset. | Writes `data/training/web_curated_dataset.json` with SHA-256 hash, sample count, and source lineage metadata. |
| `TC-22.2.05` | Negative | Handle empty web source chunks or zero available memories. | Returns valid dataset containing only available partition without division-by-zero or crash. |
| `TC-22.2.06` | Negative | Reject un-sanitized or contaminated samples attempting to enter training set. | Security filter rejects flagged items before serialization. |
| `TC-22.2.07` | Boundary | Mixture Governor with 100% web allowance or 0% web allowance configuration. | Adheres to edge ratio limits deterministically. |

---

### Suite 22.3: 4-bit QLoRA Web Fine-Tuning & Quality Gate (`test_web_trainer.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-22.3.01` | Positive | Execute 4-bit QLoRA training pipeline on curated dataset. | Successfully initializes training, completes steps, and saves candidate LoRA adapter to disk. |
| `TC-22.3.02` | Positive | Enforce hardware VRAM guardrails (< 4.0 GB peak VRAM on RTX 3050). | Dynamic batching and gradient accumulation keep peak VRAM under 4000 MB. |
| `TC-22.3.03` | Positive | Evaluate candidate adapter with `EvaluationBenchmarkSuite` against baseline. | Benchmark scores calculated across reasoning, memory retention, and safety metrics. |
| `TC-22.3.04` | Positive | Register passing candidate adapter in `CandidateAdapterRegistry`. | Adapter metadata, training loss, benchmark score, and manifest recorded with status="evaluated". |
| `TC-22.3.05` | Negative | Reject candidate adapter that regresses on baseline benchmark score. | Quality Gate rejects candidate (status="rejected") if regression threshold exceeded; prevents promotion. |
| `TC-22.3.06` | Negative | Handle OOM / GPU memory threshold warning during training. | Triggers fallback to CPU offload / reduced micro-batch size without process crash. |

---

### Suite 22.4: Unified CLI Commands & Universal Exporter (`test_cli_web_train.py`, `test_exporter.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-22.4.01` | Positive | Run `nova web train --source <url_or_topic> --max-steps 25`. | Orchestrates full pipeline: ingest $\rightarrow$ synthesize $\rightarrow$ curate $\rightarrow$ train $\rightarrow$ export cleanly. |
| `TC-22.4.02` | Positive | Run `nova web list` to display indexed web documents and curation metrics. | Formats tabular summary with source URL, chunk count, synthesized pairs, and status. |
| `TC-22.4.03` | Positive | Export trained model to Ollama `Modelfile`. | Generates valid `Modelfile` referencing base model, adapter weights, system prompt, and stop tokens. |
| `TC-22.4.04` | Positive | Export trained model to Hugging Face bundle in `models/exported/`. | Creates export directory containing adapter config, tokenizer files, and metadata manifest. |
| `TC-22.4.05` | Negative | `nova web train` with unreachable source URL or invalid arguments. | Displays clear error message with non-zero exit code without unhandled traceback. |
| `TC-22.4.06` | Boundary | `nova web list` when database has zero indexed web records. | Displays friendly "No web sources indexed" message with code 0. |

---

## 3. End-to-End Integration Scope (`test_web_training_pipeline.py`)

| Test ID | Description | Components Under Test |
|---|---|---|
| `IT-22.01` | End-to-end web ingestion $\rightarrow$ Q&A synthesis $\rightarrow$ mixture curation $\rightarrow$ QLoRA training $\rightarrow$ export. | `WebIngestionPipeline`, `InstructionPairSynthesizer`, `WebDatasetCurator`, `MixtureGovernor`, `WebQLoRATrainingPipeline`, `ModelExporter` |
| `IT-22.02` | End-to-end CLI workflow via `CliRunner` for `nova web ingest`, `nova web list`, and `nova web train`. | `src/nova/cli/main.py`, Click CLI runner, SQLite store, training artifacts |

---

## 4. Definition of Done & Quality Gate Criteria
- [ ] 100% test pass rate across all unit and integration test suites.
- [ ] Zero regressions across existing test suite (all previous sprint tests must pass).
- [ ] Zero untyped inputs at module boundaries; strict Pydantic schemas.
- [ ] Full hermetic test isolation using test fixtures and in-memory databases.
