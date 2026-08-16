"""Unified Command-Line Interface (CLI) for Project NOVA."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
import socket
from urllib.parse import urlparse

from nova.memory.backup import MemoryBackupManager
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.model.mock import MockProvider
from nova.model.ollama import OllamaProvider
from nova.model.provider import ModelProvider
from nova.orchestrator.mission import ResearchMissionRunner
from nova.orchestrator.runner import NovaOrchestrator
from nova.ui.terminal_dashboard import TerminalDashboard


def resolve_model_provider(args: argparse.Namespace) -> ModelProvider:
    """Resolve ModelProvider based on CLI args and Ollama daemon accessibility."""
    provider_choice = getattr(args, "provider", "auto")
    model_name = getattr(args, "model", None) or "nchapman/dolphin3.0-qwen2.5:3b"
    ollama_url = getattr(args, "ollama_url", "http://127.0.0.1:11434")

    if provider_choice == "mock":
        return MockProvider(model_name="mock-dolphin-3b")

    # Fast probe of Ollama port using socket
    ollama_online = False
    try:
        parsed = urlparse(ollama_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 11434
        with socket.create_connection((host, port), timeout=0.15):
            ollama_online = True
    except Exception:
        ollama_online = False

    if ollama_online:
        return OllamaProvider(base_url=ollama_url, model_name=model_name)

    if provider_choice == "ollama":
        print(f"[ERROR] Ollama daemon is not responding at {ollama_url}.", file=sys.stderr)
        print("Please start Ollama (`ollama serve`) or use `--provider mock`.", file=sys.stderr)
        sys.exit(1)

    # Auto fallback to MockProvider
    return MockProvider(
        model_name="mock-dolphin-3b",
        default_response=f"Synthesized research report on '{getattr(args, 'goal', getattr(args, 'prompt', 'query'))}'."
    )


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser with subcommands."""
    parser = argparse.ArgumentParser(
        prog="nova",
        description="Project NOVA 2.0 - Local Autonomous Cognitive Research Agent CLI",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available subcommands")

    # nova status
    status_p = subparsers.add_parser("status", help="Display system status and telemetry")
    status_p.add_argument("--json", action="store_true", help="Output status as JSON")
    status_p.add_argument("--provider", choices=["auto", "ollama", "mock"], default="auto", help="Model provider")
    status_p.add_argument("--model", type=str, default=None, help="Model name")
    status_p.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama server URL")

    # nova mission <goal>
    mission_p = subparsers.add_parser("mission", help="Run an autonomous research mission")
    mission_p.add_argument("goal", type=str, help="Research goal or investigation prompt")
    mission_p.add_argument("--max-steps", type=int, default=4, help="Maximum execution steps")
    mission_p.add_argument("--provider", choices=["auto", "ollama", "mock"], default="auto", help="Model provider")
    mission_p.add_argument("--model", type=str, default=None, help="Model name")
    mission_p.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama server URL")

    # nova backup (create / restore / list)
    backup_p = subparsers.add_parser("backup", help="Manage SQLite memory backups")
    backup_sub = backup_p.add_subparsers(dest="backup_action", help="Backup action")

    backup_create = backup_sub.add_parser("create", help="Create database backup")
    backup_create.add_argument("--db-path", type=str, default="data/memory/nova_memory.db")
    backup_create.add_argument("--backup-dir", type=str, default="data/backups")

    backup_list = backup_sub.add_parser("list", help="List existing backups")
    backup_list.add_argument("--backup-dir", type=str, default="data/backups")

    backup_restore = backup_sub.add_parser("restore", help="Restore database from backup")
    backup_restore.add_argument("backup_file", type=str, help="Path to backup .db file")
    backup_restore.add_argument("--target-db", type=str, default="data/memory/nova_memory.db")

    # nova chat
    chat_p = subparsers.add_parser("chat", help="Start interactive terminal session")
    chat_p.add_argument("--prompt", type=str, help="Single query prompt without starting loop")
    chat_p.add_argument("--provider", choices=["auto", "ollama", "mock"], default="auto", help="Model provider")
    chat_p.add_argument("--model", type=str, default=None, help="Model name")
    chat_p.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama server URL")

    # nova serve
    serve_p = subparsers.add_parser("serve", help="Launch FastAPI REST & WebSocket server")
    serve_p.add_argument("--host", type=str, default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8000)

    # nova web (ingest / list)
    web_p = subparsers.add_parser("web", help="Autonomous web scraping, cleansing & ingestion pipeline")
    web_sub = web_p.add_subparsers(dest="web_action", help="Web ingestion action")

    web_ingest = web_sub.add_parser("ingest", help="Scrape, sanitize, chunk, and index a webpage or arXiv paper")
    web_ingest.add_argument("target", type=str, help="Target URL or arXiv topic/ID")
    web_ingest.add_argument("--arxiv", action="store_true", help="Ingest from arXiv academic repository")
    web_ingest.add_argument("--force", action="store_true", help="Force refresh even if content already indexed")
    web_ingest.add_argument("--db-path", type=str, default="data/memory/nova_memory.db", help="SQLite memory DB path")
    web_ingest.add_argument("--chunk-size", type=int, default=512, help="Token chunk size")
    web_ingest.add_argument("--overlap", type=int, default=64, help="Token overlap size")
    web_ingest.add_argument("--json", action="store_true", help="Output result as JSON")

    web_list = web_sub.add_parser("list", help="List ingested web documents")
    web_list.add_argument("--limit", type=int, default=20, help="Maximum documents to display")
    web_list.add_argument("--db-path", type=str, default="data/memory/nova_memory.db", help="SQLite memory DB path")
    web_list.add_argument("--json", action="store_true", help="Output documents list as JSON")

    web_train = web_sub.add_parser("train", help="End-to-end web Q&A synthesis, curation & 4-bit QLoRA fine-tuning")
    web_train.add_argument("--source", type=str, default=None, help="Target URL or arXiv topic/ID to ingest and train on")
    web_train.add_argument("--arxiv", action="store_true", help="Treat source as arXiv academic repository")
    web_train.add_argument("--max-steps", type=int, default=25, help="Maximum QLoRA training steps")
    web_train.add_argument("--db-path", type=str, default="data/memory/nova_memory.db", help="SQLite memory DB path")
    web_train.add_argument("--output-dir", type=str, default="models/candidates", help="Candidate adapter output directory")
    web_train.add_argument("--export-dir", type=str, default="models/exported", help="Universal model export root directory")
    web_train.add_argument("--provider", choices=["auto", "ollama", "mock"], default="auto", help="Model provider for synthesis")
    web_train.add_argument("--model", type=str, default=None, help="Model name")
    web_train.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama server URL")
    web_train.add_argument("--json", action="store_true", help="Output train summary as JSON")

    return parser



async def run_status_command(args: argparse.Namespace) -> int:
    """Execute status subcommand."""
    provider = resolve_model_provider(args)
    orchestrator = NovaOrchestrator(provider=provider)
    await orchestrator.initialize()
    status = orchestrator.get_status()

    if getattr(args, "json", False):
        print(json.dumps(status, indent=2))
    else:
        dashboard = TerminalDashboard()
        dashboard.print_dashboard(status)

    await orchestrator.shutdown()
    return 0


async def run_mission_command(args: argparse.Namespace) -> int:
    """Execute research mission subcommand."""
    provider = resolve_model_provider(args)
    print(f"\n[NOVA] Initiating Autonomous Research Mission: '{args.goal}'")
    print(f"[NOVA] Model Provider: {provider.model_name}\n")
    runner = ResearchMissionRunner(provider=provider)
    result = await runner.execute_mission(args.goal, max_steps=args.max_steps)

    print("=" * 70)
    print(f" MISSION REPORT: {result.mission_id}")
    print(f" Status: {result.status.value.upper()} | Confidence: {result.confidence_score:.2f} | Duration: {result.duration_seconds:.2f}s")
    print("-" * 70)
    print(result.synthesis_report)
    print("=" * 70 + "\n")
    return 0 if result.status.value == "completed" else 1


def run_backup_command(args: argparse.Namespace) -> int:
    """Execute backup subcommand."""
    action = getattr(args, "backup_action", None)
    if action == "create":
        db_path = Path(args.db_path)
        backup_dir = Path(args.backup_dir)
        if not db_path.exists():
            db_path.parent.mkdir(parents=True, exist_ok=True)
            async def _init_store() -> None:
                store = SQLiteMemoryStore(db_url=f"sqlite+aiosqlite:///{db_path}")
                await store.initialize()
                await store.close()
            asyncio.run(_init_store())

        path = MemoryBackupManager.create_backup(db_path, backup_dir)
        print(f"[OK] Backup created: {path}")
        return 0

    elif action == "list":
        backup_dir = Path(args.backup_dir)
        backups = MemoryBackupManager.list_backups(backup_dir)
        print(f"\nFound {len(backups)} backups in {backup_dir}:")
        for b in backups:
            print(f" - {b['filename']} ({b['size_bytes']} bytes, verified={b['verified']}, date={b['created_at']})")
        return 0

    elif action == "restore":
        backup_file = Path(args.backup_file)
        target_db = Path(args.target_db)
        try:
            MemoryBackupManager.restore_backup(backup_file, target_db)
            print(f"[OK] Database restored from {backup_file} -> {target_db}")
            return 0
        except Exception as e:
            print(f"[ERROR] Restore failed: {e}", file=sys.stderr)
            return 1

    else:
        print("Please specify a backup action: create, list, or restore")
        return 1


async def run_chat_command(args: argparse.Namespace) -> int:
    """Execute chat subcommand."""
    provider = resolve_model_provider(args)
    orchestrator = NovaOrchestrator(provider=provider)
    await orchestrator.initialize()

    if getattr(args, "prompt", None):
        res = await orchestrator.process_query(args.prompt)
        print(f"\nNova: {res['response']}\n")
    else:
        print(f"\n=== Project NOVA 2.0 Interactive Session (Model: {provider.model_name}) ===")
        print("Type 'exit' or 'quit' to end the session.\n")
        while True:
            try:
                user_input = input("You > ").strip()
                if not user_input or user_input.lower() in ("exit", "quit"):
                    break
                res = await orchestrator.process_query(user_input)
                print(f"\nNova > {res['response']}\n")
            except (KeyboardInterrupt, EOFError):
                break

    await orchestrator.shutdown()
    return 0


async def run_web_command(args: argparse.Namespace) -> int:
    """Execute web scraping and ingestion subcommand."""
    from nova.scraping.pipeline import WebIngestionPipeline
    from nova.scraping.chunker import SemanticTextChunker

    action = getattr(args, "web_action", None)
    db_path = getattr(args, "db_path", "data/memory/nova_memory.db")

    if action == "ingest":
        target = args.target
        is_arxiv = getattr(args, "arxiv", False)
        force = getattr(args, "force", False)
        chunk_size = getattr(args, "chunk_size", 512)
        overlap = getattr(args, "overlap", 64)
        as_json = getattr(args, "json", False)

        chunker = SemanticTextChunker(chunk_size_tokens=chunk_size, overlap_tokens=overlap)
        pipeline = WebIngestionPipeline(db_path=db_path, chunker=chunker)
        await pipeline.initialize()

        if not as_json:
            print(f"\n[NOVA] Ingesting {'arXiv paper' if is_arxiv else 'web document'}: '{target}'...")

        if is_arxiv:
            result = await pipeline.ingest_arxiv(target, force_refresh=force)
        else:
            result = await pipeline.ingest_url(target, force_refresh=force)

        if as_json:
            print(result.model_dump_json(indent=2))
        else:
            print("=" * 70)
            print(f" WEB INGESTION REPORT: {result.document_id}")
            print(f" Target URL / Topic: {result.url}")
            print(f" Title:             {result.title or '(None)'}")
            print(f" Status:            {result.status.value.upper()}")
            print(f" Chunks Generated:  {result.chunks_count} ({result.total_tokens} total tokens)")
            print(f" Risk Score:        {result.security_audit.risk_score:.2f} (Safe: {result.security_audit.is_safe})")
            if result.security_audit.pii_redacted_count > 0:
                print(f" PII Scrubbed:      {result.security_audit.pii_redacted_count} entities")
            if result.security_audit.detected_patterns:
                print(f" Injections Caught: {', '.join(result.security_audit.detected_patterns)}")
            print(f" Execution Time:    {result.duration_seconds:.2f}s")
            if result.error_message:
                print(f" Notice/Error:      {result.error_message}")
            print("=" * 70 + "\n")

        return 0 if result.status.value in ("completed", "skipped") else 1

    elif action == "list":
        as_json = getattr(args, "json", False)
        limit = getattr(args, "limit", 20)

        pipeline = WebIngestionPipeline(db_path=db_path)
        await pipeline.initialize()
        docs = await pipeline.list_documents(limit=limit)

        if as_json:
            print(json.dumps(docs, indent=2))
        else:
            if not docs:
                print(f"\nNo web sources indexed in {db_path}.")
                print("Tip: Run `nova web ingest <url_or_arxiv_id>` to ingest web knowledge.\n")
            else:
                print(f"\nFound {len(docs)} ingested web documents in {db_path}:")
                print("-" * 80)
                print(f"{'TITLE':<35} | {'STATUS':<11} | {'CHARS':<8} | {'URL'}")
                print("-" * 80)
                for d in docs:
                    title = (d.get("title") or "Untitled")[:32]
                    status = (d.get("status") or "").upper()
                    chars = str(d.get("cleaned_char_count") or 0)
                    url = d.get("url") or ""
                    print(f"{title:<35} | {status:<11} | {chars:<8} | {url}")
                print("-" * 80 + "\n")
        return 0

    elif action == "train":
        from nova.training.synthesis import InstructionPairSynthesizer, SynthesisConfig
        from nova.training.web_curator import WebDatasetCurator, CuratedWebSample, WebCuratorConfig
        from nova.training.web_trainer import WebQLoRATrainingPipeline, WebTrainingConfig
        from nova.training.exporter import ModelExporter

        source = getattr(args, "source", None)
        is_arxiv = getattr(args, "arxiv", False)
        max_steps = getattr(args, "max_steps", 25)
        output_dir = getattr(args, "output_dir", "models/candidates")
        export_dir = getattr(args, "export_dir", "models/exported")
        as_json = getattr(args, "json", False)

        pipeline = WebIngestionPipeline(db_path=db_path)
        await pipeline.initialize()

        # Step 1: Ingest source if provided
        if source:
            if not as_json:
                print(f"\n[NOVA WEB TRAIN] Step 1/5: Ingesting source '{source}'...")
            if is_arxiv:
                await pipeline.ingest_arxiv(source)
            else:
                await pipeline.ingest_url(source)

        chunks = await pipeline.get_all_chunks(limit=100)
        if not chunks:
            err_msg = "No document chunks available for training. Please specify `--source <url>` or ingest pages first."
            if as_json:
                print(json.dumps({"status": "failed", "error": err_msg}))
            else:
                print(f"[ERROR] {err_msg}", file=sys.stderr)
            return 1

        if not as_json:
            print(f"[NOVA WEB TRAIN] Step 2/5: Synthesizing Q&A instruction pairs from {len(chunks)} chunks...")

        provider = resolve_model_provider(args)
        synthesizer = InstructionPairSynthesizer(provider=provider)
        qa_pairs = await synthesizer.synthesize_from_chunks(chunks)

        if not qa_pairs:
            err_msg = "Failed to synthesize instruction pairs from available chunks."
            if as_json:
                print(json.dumps({"status": "failed", "error": err_msg}))
            else:
                print(f"[ERROR] {err_msg}", file=sys.stderr)
            return 1

        if not as_json:
            print(f"[NOVA WEB TRAIN] Step 3/5: Curating & mixture-governing dataset ({len(qa_pairs)} raw pairs)...")

        web_samples = [CuratedWebSample.from_qa_pair(p) for p in qa_pairs]
        curator = WebDatasetCurator()
        dataset = curator.curate(web_samples)
        dataset_path = Path("data/training/web_curated_dataset.json")
        dataset.save_to_json(dataset_path)

        if not as_json:
            print(f"[NOVA WEB TRAIN] Step 4/5: Executing 4-bit QLoRA training ({max_steps} steps, RTX 3050 bounds)...")

        trainer = WebQLoRATrainingPipeline(
            config=WebTrainingConfig(max_steps=max_steps, output_dir=output_dir)
        )
        report = trainer.train(dataset)

        if not as_json:
            print(f"[NOVA WEB TRAIN] Step 5/5: Exporting Ollama Modelfile & HF deployment bundle...")

        exporter = ModelExporter(export_root=export_dir)
        modelfile_path = exporter.export_ollama_modelfile(
            adapter_dir=report.adapter_path,
            model_name=report.candidate_id,
        )
        hf_bundle_path = exporter.export_hf_bundle(
            adapter_dir=report.adapter_path,
            model_name=report.candidate_id,
        )

        if as_json:
            out = report.model_dump()
            out["modelfile"] = str(modelfile_path)
            out["hf_bundle"] = str(hf_bundle_path)
            print(json.dumps(out, indent=2))
        else:
            print("\n" + "=" * 70)
            print(f" WEB QLORA TRAINING & EXPORT COMPLETE: {report.candidate_id}")
            print(f" Status:            {report.status.upper()}")
            print(f" Total Steps:       {report.total_steps}")
            print(f" Loss (Init/Final): {report.initial_loss:.4f} -> {report.final_loss:.4f} (-{report.loss_reduction_pct:.1f}%)")
            print(f" Peak VRAM:         {report.peak_vram_mb:.1f} MB (Safety limit: 4000 MB)")
            print(f" Benchmark Score:   {report.benchmark_score:.4f} (Passed: {report.benchmark_passed})")
            print(f" Adapter Directory: {report.adapter_path}")
            print(f" Ollama Modelfile:  {modelfile_path}")
            print(f" HuggingFace Bundle:{hf_bundle_path}")
            print(f" Duration:          {report.duration_seconds:.2f}s")
            print("=" * 70 + "\n")

        return 0 if report.status == "completed" else 1

    else:
        print("Please specify a web action: ingest, list, or train", file=sys.stderr)
        return 1


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 0

    if args.command == "status":
        return asyncio.run(run_status_command(args))
    elif args.command == "mission":
        return asyncio.run(run_mission_command(args))
    elif args.command == "backup":
        return run_backup_command(args)
    elif args.command == "chat":
        return asyncio.run(run_chat_command(args))
    elif args.command == "web":
        return asyncio.run(run_web_command(args))
    elif args.command == "serve":
        import uvicorn
        from nova.api.app import create_app
        app = create_app()
        uvicorn.run(app, host=args.host, port=args.port)
        return 0
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())

