# Architecture: Web Q&A Synthesis, Mixture Governance & 4-bit QLoRA Pipeline

## Document Metadata
- **Sprint:** Sprint 22 (Web Q&A Dataset Synthesis, 4-bit QLoRA Web Fine-Tuning & Universal Verification)
- **Phase:** Phase 14 (Internet & Web Ingestion Training Pipeline)
- **Author:** Dev Architect & Senior SDE
- **Status:** APPROVED & ARCHIVED

---

## 1. System Architecture Diagram

```mermaid
flowchart TD
    A[Indexed Semantic Chunks<br/>SQLite: document_chunks] --> B[InstructionPairSynthesizer<br/>Dolphin 3B Local Provider]
    B -->|Multi-Perspective Synthesis| C[Raw Q&A Pairs<br/>ChatML Formatted]
    C --> D[FactualAlignmentValidator<br/>Source Overlap & Hallucination Guard]
    D --> E[WebDatasetCurator<br/>Shannon Entropy & Jaccard Deduplication]
    F[Organic User Memories<br/>data/memory/nova_memory.db] --> G[MixtureGovernor<br/>Cap: Web <= 40%, Memories >= 60%]
    E --> G
    G --> H[CuratedWebDataset<br/>Partitioned Train / Val / Test<br/>SHA-256 Manifest]
    H --> I[WebQLoRATrainingPipeline<br/>RTX 3050 4-bit NF4 Engine<br/>Peak VRAM < 4.0 GB]
    I --> J[EvaluationBenchmarkSuite<br/>Quality Gate Verification]
    J -->|Pass| K[CandidateAdapterRegistry<br/>models/candidates/]
    K --> L[ModelExporter<br/>Universal Exporter Engine]
    L --> M[Ollama Modelfile<br/>models/exported/nova-dolphin-web/Modelfile]
    L --> N[HuggingFace PEFT Bundle<br/>models/exported/nova-dolphin-web/huggingface/]
```

---

## 2. Architectural Pillars

### 2.1 Multi-Perspective Q&A Synthesis
The `InstructionPairSynthesizer` generates training samples across 4 distinct cognitive perspectives:
1. **Conceptual:** Explains core principles, architectures, and theoretical foundations.
2. **Procedural / Code:** Step-by-step implementation instructions and technical workflows.
3. **Comparative / Analytical:** Architectural trade-offs, benchmarks, and comparative advantages.
4. **Edge Case:** Boundary conditions, failure modes, error mitigation, and safety considerations.

### 2.2 Factual Grounding & Hallucination Shield
Every candidate Q&A pair is screened through `FactualAlignmentValidator`. Only samples whose answers exhibit factual overlap ($\ge 0.35$ content word alignment) with the source chunk context are accepted. Hallucinated, off-topic, or ungrounded responses are discarded prior to curation.

### 2.3 Shannon Entropy & Mixture Governance
- **Information Density:** Samples with Shannon character entropy $< 2.2$ (repetitive boilerplate, gibberish) are filtered out.
- **Deduplication:** Near-duplicate samples with Jaccard n-gram similarity $\ge 0.85$ are pruned.
- **Anti-Catastrophic Forgetting:** The `MixtureGovernor` limits web synthetic data to $\le 40\%$ of the training mixture, reserving $\ge 60\%$ for organic user memories to preserve conversational grounding.
- **Provenance:** Curated splits (80% train, 10% validation, 10% test) are cryptographically hashed and sealed with a composite SHA-256 checksum in `WebDatasetManifest`.

### 2.4 Resource-Governed 4-bit QLoRA Fine-Tuning
- **Hardware Envelope:** Dedicated for NVIDIA RTX 3050 Laptop GPU (6GB VRAM) with hard safety ceiling $< 4.0$ GB peak VRAM.
- **Optimization Strategy:** 4-bit NF4 quantization, double quantization, paged 8-bit AdamW optimizer, gradient checkpointing, rank $r=8$, alpha $\alpha=16$.
- **Evaluation Quality Gate:** Candidate adapters undergo automated benchmarking with `EvaluationBenchmarkSuite`. Adapters meeting the threshold ($\ge 0.70$) are registered in `CandidateAdapterRegistry`.

### 2.5 Universal Export Engine
- **Ollama Modelfile:** Automatically generates `Modelfile` referencing base model, adapter weights, ChatML formatting, and stopping parameters.
- **Hugging Face Bundle:** Creates standalone PEFT directory with `adapter_config.json`, README model card, and metadata manifest.
