# Phase 14 Architecture Plan: Internet & Web Ingestion Training Pipeline

## Overview & Goal
Enable **Project NOVA 2.0** to autonomously fetch, cleanse, verify, and fine-tune its neural network from **public web sources, academic papers (arXiv), and live documentation URLs**, all while operating within local RTX 3050 (6GB VRAM) hardware guardrails and zero cloud costs.

---

## Technical Challenges & Architecture Guardrails

1. **Web Noise & Boilerplate Removal:** Raw web HTML contains ads, navigation headers, and scripts. We must extract high-density semantic text.
2. **AI Prompt-Injection & Poisoning Defense:** Untrusted web text may contain hidden prompt injections. All web content must pass through a strict security sanitizer.
3. **Structured Q&A Synthesis for Fine-Tuning:** Raw articles cannot be fed directly as raw text. NOVA must convert scraped web text into high-quality **Instruction-Tuning / Q&A pairs** (`<|im_start|>user ... <|im_end|><|im_start|>assistant ... <|im_end|>`) using the local model.
4. **Hardware & VRAM Safety:** Web scraping, dataset generation, and 4-bit QLoRA fine-tuning must maintain strict peak VRAM limits (< 5.5 GB) on the RTX 3050 GPU.

---

## Proposed Sprint Breakdown & Effort Estimation

| Sprint | Focus Area | Core Deliverables | Estimated Effort |
|---|---|---|---|
| **Sprint 21** | **Web Ingestion, Cleansing & Knowledge Indexing** | - `URLDocumentFetcher` & `RobotsChecker`<br>- HTML-to-Markdown & Boilerplate stripper (`ContentCleanser`)<br>- Web security sanitizer & Prompt-Injection shield (`WebSecuritySanitizer`)<br>- Semantic chunker & SQLite web knowledge store (`WebIngestionPipeline`) | COMPLETED (31/31 Tests Green) |
| **Sprint 22** | **Web Q&A Dataset Synthesis & QLoRA Fine-Tuning** | - Local Model Q&A Pair Synthesizer<br>- Web Dataset Curator & Deduplicator (`MixtureGovernor`)<br>- CLI commands: `nova web ingest`, `nova web train`<br>- End-to-end integration tests (100% Green) | Next Sprint |

---

## Component Architecture

```mermaid
flowchart TD
    subgraph Ingestion ["Sprint 21: Ingestion & Security Cleansing"]
        URL["Web URL / Search Query / Topic"] --> Fetcher["URLDocumentFetcher\n(httpx / arXiv / Web Search)"]
        Fetcher --> Cleaner["ContentCleanser & Sanitizer\n(Strips ads, boilerplate, scripts)"]
        Cleaner --> Sec["Prompt-Injection Shield\n(Security Sanitizer)"]
        Sec --> Chunker["SemanticTextChunker\n(Sliding window chunks)"]
        Chunker --> DB[("SQLite Web Knowledge Store\ndata/memory/nova_memory.db")]
    end

    subgraph Training ["Sprint 22: Q&A Synthesis & Fine-Tuning"]
        DB --> Synthesizer["InstructionPairSynthesizer\n(Local Dolphin 3B Q&A Generator)"]
        Synthesizer --> Curator["WebDatasetCurator\n(Deduplicator & QualityGate)"]
        Curator --> Dataset["data/training/web_curated_dataset.json"]
        Dataset --> Trainer["QLoRATrainer (4-bit NF4 on RTX 3050)"]
        Trainer --> Adapter["models/candidates/candidate-web-qlora-xxx/"]
        Adapter --> Benchmark["EvaluationBenchmarkSuite & Universal Exporter"]
    end
```
