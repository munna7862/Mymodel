"""End-to-End Integration tests for Phase 14 / Sprint 22 Web Training Pipeline."""

from pathlib import Path
import pytest

from nova.model.mock import MockProvider
from nova.scraping.chunker import SemanticTextChunker
from nova.scraping.pipeline import WebIngestionPipeline
from nova.scraping.schemas import ScrapedDocument
from nova.training.adapter_registry import CandidateAdapterRegistry
from nova.training.exporter import ModelExporter
from nova.training.synthesis import InstructionPairSynthesizer, SynthesisConfig
from nova.training.web_curator import CuratedWebSample, WebCuratorConfig, WebDatasetCurator
from nova.training.web_trainer import WebQLoRATrainingPipeline, WebTrainingConfig


@pytest.mark.asyncio
async def test_full_web_training_and_export_lifecycle(tmp_path: Path):
    """IT-22.01: Complete lifecycle from web document indexing to QLoRA candidate export."""
    db_path = tmp_path / "lifecycle_memory.db"
    candidates_dir = tmp_path / "candidates"
    export_dir = tmp_path / "exported"

    # Step 1: Web Ingestion
    pipeline = WebIngestionPipeline(
        db_path=str(db_path),
        chunker=SemanticTextChunker(chunk_size_tokens=100, overlap_tokens=20),
    )
    await pipeline.initialize()

    # Ingest document via mocked raw payload
    raw_html = """
    <html>
    <head><title>Deep QLoRA Fine Tuning</title></head>
    <body>
        <article>
            <h1>Deep QLoRA Fine-Tuning Guide</h1>
            <p>Parameter-Efficient Fine-Tuning (PEFT) using 4-bit Quantized Low-Rank Adaptation (QLoRA)
            enables fine-tuning large language models on consumer hardware like RTX 3050 laptops.</p>
            <p>The method uses Double Quantization to compress quantization constants, and Paged Optimizers
            to prevent GPU memory spikes during gradient accumulation steps.</p>
        </article>
    </body>
    </html>
    """
    scraped_doc = ScrapedDocument(
        url="https://docs.nova.ai/qlora-guide",
        status_code=200,
        raw_content=raw_html,
        content_type="text/html",
    )
    ingest_result = await pipeline.ingest_scraped_document(scraped_doc)
    assert ingest_result.status.value == "completed"
    assert ingest_result.chunks_count > 0

    # Retrieve all chunks
    chunks = await pipeline.get_all_chunks()
    assert len(chunks) > 0

    # Step 2: Instruction Q&A Synthesis
    synthesizer = InstructionPairSynthesizer(
        provider=MockProvider(model_name="mock-dolphin-3b"),
        config=SynthesisConfig(min_chunk_tokens=10),
    )
    qa_pairs = await synthesizer.synthesize_from_chunks(chunks)
    assert len(qa_pairs) > 0
    for p in qa_pairs:
        assert p.is_aligned is True
        assert "<|im_start|>user" in p.chatml_text

    # Step 3: Dataset Curation & Mixture Governance
    curator = WebDatasetCurator(
        config=WebCuratorConfig(min_tokens=5, min_entropy=1.5, train_ratio=0.8, val_ratio=0.1, test_ratio=0.1)
    )
    web_samples = [CuratedWebSample.from_qa_pair(p) for p in qa_pairs]
    dataset = curator.curate(web_samples=web_samples)
    dataset_file = tmp_path / "curated_dataset.json"
    dataset.save_to_json(dataset_file)
    assert dataset_file.exists()
    assert dataset.manifest.dataset_checksum != ""

    # Step 4: 4-bit QLoRA Training & Quality Gate
    registry = CandidateAdapterRegistry(base_dir=candidates_dir)
    trainer = WebQLoRATrainingPipeline(
        config=WebTrainingConfig(
            max_steps=10,
            output_dir=str(candidates_dir),
            max_vram_gb=4.0,
            min_benchmark_score=0.65,
        ),
        registry=registry,
    )
    report = trainer.train(dataset, candidate_name="candidate_integration_test")
    assert report.status == "completed"
    assert report.benchmark_passed is True
    assert report.peak_vram_mb <= 4000.0

    # Step 5: Universal Model Export
    exporter = ModelExporter(export_root=export_dir)
    modelfile = exporter.export_ollama_modelfile(
        adapter_dir=report.adapter_path,
        model_name="nova-integration-adapter",
    )
    hf_bundle = exporter.export_hf_bundle(
        adapter_dir=report.adapter_path,
        model_name="nova-integration-adapter",
    )

    assert modelfile.exists()
    assert (hf_bundle / "adapter_config.json").exists()
    assert (hf_bundle / "export_manifest.json").exists()
