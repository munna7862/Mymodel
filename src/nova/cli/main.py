"""Unified Command-Line Interface (CLI) for Project NOVA."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
import socket
import sqlite3
from urllib.parse import urlparse

from nova.memory.backup import MemoryBackupManager
from nova.memory.recall import RecallReport, local_provider
from nova.model.mock import MockProvider
from nova.model.ollama import OllamaProvider
from nova.model.provider import ModelProvider
from nova.orchestrator.mission import ResearchMissionRunner, save_verified
from nova.ui.research_report import render_evidence, render_web
from nova.search.live import ENGINES, LiveResearch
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
        # Pass the exact tag through. A related tag may require much more VRAM.
        return OllamaProvider(base_url=ollama_url, model_name=model_name)

    if provider_choice == "ollama":
        print(f"[ERROR] Ollama daemon is not responding at {ollama_url}.", file=sys.stderr)
        print("Please start Ollama (`ollama serve`) or use `--provider mock`.", file=sys.stderr)
        sys.exit(1)

    print("[NOVA] Ollama unavailable. Using the mock provider.", file=sys.stderr)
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

    maintenance = subparsers.add_parser("maintenance", help="Plan or run knowledge maintenance with optional public questions")
    maintenance.add_argument("action", choices=["gaps", "plan", "run", "watch", "status"])
    maintenance.add_argument("--research", action="append", default=[], metavar="QUESTION",
                             help="Authorize this public question and an evidence check for this run or watch session. "
                                  "Repeat for up to 20 questions. Plan only previews.")
    maintenance.add_argument("--search-provider", choices=ENGINES, default="duckduckgo")
    maintenance.add_argument("--config", type=Path, default=Path("config/scheduler.yaml"))
    maintenance.add_argument("--model", default="nchapman/dolphin3.0-qwen2.5:3b")

    # nova status
    status_p = subparsers.add_parser("status", help="Display system status and telemetry")
    status_p.add_argument("--json", action="store_true", help="Output status as JSON")
    status_p.add_argument("--provider", choices=["auto", "ollama", "mock"], default="auto", help="Model provider")
    status_p.add_argument("--model", type=str, default=None, help="Model name")
    status_p.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama server URL")

    # nova mission <goal>
    mission_p = subparsers.add_parser("mission", help="Run an autonomous research mission")
    mission_p.add_argument("goal", type=str, help="Research goal or investigation prompt")
    mission_p.add_argument("--refresh", action="store_true", help="Recheck previously verified findings")
    mission_p.add_argument("--online", action="store_true", help="Allow goal-derived searches and public HTTPS downloads")
    mission_p.add_argument("--search-provider", choices=ENGINES, default="duckduckgo")
    mission_p.add_argument("--max-steps", type=int, choices=range(1, 51), metavar="N", default=4, help="Maximum execution steps")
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
    chat_p.add_argument("--no-recall", action="store_true", help="Skip verified research lookup")
    chat_p.add_argument("--prompt", type=str, help="Single query prompt without starting loop")
    chat_p.add_argument("--provider", choices=["auto", "ollama", "mock"], default="auto", help="Model provider")
    chat_p.add_argument("--model", type=str, default=None, help="Model name")
    chat_p.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama server URL")

    def web_options(command: argparse.ArgumentParser) -> None:
        command.add_argument("--enable-web-research", action="store_true",
                             help="Permit explicitly online research missions on this server")
        command.add_argument("--search-provider", choices=ENGINES, default="duckduckgo")

    # nova serve
    serve_p = subparsers.add_parser("serve", help="Launch FastAPI REST & WebSocket server")
    web_options(serve_p)
    serve_p.add_argument("--host", type=str, default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8000)

    serve_p.add_argument("--provider", choices=["auto", "ollama", "mock"], default="auto")
    serve_p.add_argument("--model")
    serve_p.add_argument("--ollama-url", default="http://127.0.0.1:11434")

    # nova dashboard / nova ui
    for cmd_name in ["dashboard", "ui"]:
        dash_p = subparsers.add_parser(cmd_name, help="Launch modern Web GUI Dashboard & Telemetry Visualizer")
        web_options(dash_p)
        dash_p.add_argument("--host", type=str, default="127.0.0.1", help="Host binding address")
        dash_p.add_argument("--port", type=int, default=8000, help="Port to listen on")
        dash_p.add_argument("--no-browser", action="store_true", help="Do not automatically open web browser")
        dash_p.add_argument("--provider", choices=["auto", "ollama", "mock"], default="auto", help="Model provider")
        dash_p.add_argument("--model", type=str, default=None, help="Model name")
        dash_p.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama server URL")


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

    web_search = web_sub.add_parser("search", help="Autonomous multi-engine web search, recursive citation crawling & synthesis")
    web_search.add_argument("query", type=str, help="Search query or topic to investigate")
    web_search.add_argument("--depth", type=int, default=1, help="Recursive citation crawl depth (0=search only, 1-2=crawl children)")
    web_search.add_argument("--max-sources", type=int, default=5, help="Maximum search sources/pages to process")
    web_search.add_argument("--provider", choices=["auto", "duckduckgo", "searxng", "mock"], default="auto", help="Search engine provider")
    web_search.add_argument("--searxng-url", type=str, default="http://localhost:8080", help="SearXNG instance URL if using searxng")
    web_search.add_argument("--dossier", action="store_true", help="Generate and save Markdown research dossier")
    web_search.add_argument("--output-dir", type=str, default="data/research/dossiers", help="Directory to save research dossiers")
    web_search.add_argument("--db-path", type=str, default="data/memory/nova_memory.db", help="SQLite memory DB path")
    web_search.add_argument("--json", action="store_true", help="Output search and synthesis result as JSON")
    web_search.add_argument("--no-crawl", action="store_true", help="Disable recursive citation crawling")

    # nova memory (graph / reconcile / export)
    memory_p = subparsers.add_parser("memory", help="Authoritative Entity-Relation Knowledge Graph & Truth Maintenance")
    memory_sub = memory_p.add_subparsers(dest="memory_action", help="Memory Knowledge Graph action")

    history = memory_sub.add_parser("history", help="Show recent verified research refresh decisions")
    history.add_argument("--limit", type=int, default=20, choices=range(1, 101), metavar="N")
    mem_graph = memory_sub.add_parser("graph", help="Query and visualize entity-relation knowledge graph")
    mem_graph.add_argument("--entity", type=str, default=None, help="Target center entity name to inspect")
    mem_graph.add_argument("--hops", type=int, default=2, help="k-hop radius neighborhood distance")
    mem_graph.add_argument("--format", choices=["ascii", "json", "graphml"], default="ascii", help="Output visualization format")
    mem_graph.add_argument("--export", type=str, default=None, help="File path to save graph export")
    mem_graph.add_argument("--db-path", type=str, default="data/memory/nova_memory.db", help="SQLite DB path")

    mem_reconcile = memory_sub.add_parser("reconcile", help="Audit knowledge base and resolve belief contradictions")
    mem_reconcile.add_argument("--dry-run", action="store_true", help="Preview contradictions without committing revisions")
    mem_reconcile.add_argument("--db-path", type=str, default="data/memory/nova_memory.db", help="SQLite DB path")
    mem_reconcile.add_argument("--json", action="store_true", help="Output reconciliation report as JSON")

    mem_export = memory_sub.add_parser("export", help="Export full knowledge graph to JSON or GraphML")
    mem_export.add_argument("--output", type=str, required=True, help="Destination output file path")
    mem_export.add_argument("--format", choices=["json", "graphml"], default="json", help="Export file format")
    mem_export.add_argument("--db-path", type=str, default="data/memory/nova_memory.db", help="SQLite DB path")

    # nova training (dpo)
    training_p = subparsers.add_parser("training", help="Training pipelines and alignment governance")
    training_sub = training_p.add_subparsers(dest="training_action", help="Training action")

    train_dpo = training_sub.add_parser("dpo", help="Mine preference pairs and execute 4-bit DPO fine-tuning")
    train_dpo.add_argument("--journal-path", type=str, default="data/metacognition/error_journal.json", help="Path to error journal records")
    train_dpo.add_argument("--output-dir", type=str, default="models/dpo_adapter", help="DPO LoRA adapter output directory")
    train_dpo.add_argument("--base-model", type=str, default="nchapman/dolphin3.0-qwen2.5:3b", help="Base model for alignment")
    train_dpo.add_argument("--beta", type=float, default=0.1, help="DPO temperature beta parameter")
    train_dpo.add_argument("--epochs", type=int, default=3, help="Training epochs")
    train_dpo.add_argument("--vram-limit", type=float, default=4.0, help="Maximum allowed VRAM in GB")
    train_dpo.add_argument("--json", action="store_true", help="Output metrics as JSON")

    # nova learning (Sprint 43 opt-in consent)
    from nova.cli.learning_cmd import add_learning_parser
    add_learning_parser(subparsers)

    # nova doctor (Sprint 44 stale locks and pointer repair)
    from nova.cli.doctor_cmd import add_doctor_parser
    add_doctor_parser(subparsers)

    # nova model (hot-reload / canary)
    model_p = subparsers.add_parser("model", help="Live model runtime hot-reloading and canary telemetry")
    model_sub = model_p.add_subparsers(dest="model_action", help="Model runtime action")

    model_hr = model_sub.add_parser("hot-reload", help="Hot-reload model adapter into live Ollama daemon")
    model_hr.add_argument("--model-tag", type=str, required=True, help="Target model tag (e.g. nova-champion:latest)")
    model_hr.add_argument("--base-model", type=str, default="nchapman/dolphin3.0-qwen2.5:3b", help="Base model")
    model_hr.add_argument("--adapter-path", type=str, default=None, help="Path to LoRA adapter weights")
    model_hr.add_argument("--system-prompt", type=str, default=None, help="Custom system prompt")
    model_hr.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama daemon URL")
    model_hr.add_argument("--json", action="store_true", help="Output hot-reload result as JSON")

    model_canary = model_sub.add_parser("canary", help="Canary health monitoring and automated rollback")
    canary_sub = model_canary.add_subparsers(dest="canary_action", help="Canary action")

    canary_status = canary_sub.add_parser("status", help="Display canary telemetry and latency metrics")
    canary_status.add_argument("--model-tag", type=str, default="nova-champion:latest", help="Model tag")
    canary_status.add_argument("--baseline-latency", type=float, default=100.0, help="Baseline latency in ms")
    canary_status.add_argument("--json", action="store_true", help="Output telemetry as JSON")

    canary_probe = canary_sub.add_parser("probe", help="Run on-demand shadow health probe")
    canary_probe.add_argument("--model-tag", type=str, default="nova-champion:latest", help="Model tag")
    canary_probe.add_argument("--prompt", type=str, default="Diagnostic probe", help="Probe test prompt")
    canary_probe.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama daemon URL")
    canary_probe.add_argument("--json", action="store_true", help="Output probe result as JSON")

    canary_rollback = canary_sub.add_parser("rollback", help="Manually trigger model rollback to previous champion")
    canary_rollback.add_argument("--reason", type=str, default="Manual CLI rollback", help="Rollback reason")
    canary_rollback.add_argument("--registry-dir", type=str, default="models/registry", help="Model registry path")
    canary_rollback.add_argument("--champion-dir", type=str, default="models/champion",
                                 help="Directory holding the active champion pointer for this registry")
    canary_rollback.add_argument("--json", action="store_true", help="Output rollback event as JSON")

    # nova plan <goal>
    plan_p = subparsers.add_parser("plan", help="Autonomous ReAct multi-step tool planning and DAG execution")
    plan_p.add_argument("goal", type=str, help="High-level goal or objective to decompose and execute")
    plan_p.add_argument("--interactive", action="store_true", help="Prompt for interactive step approval before each tool execution")
    plan_p.add_argument("--dry-run", action="store_true", help="Generate and visualize DAG plan without executing tools")
    plan_p.add_argument("--max-steps", type=int, default=10, help="Maximum allowed plan steps")
    plan_p.add_argument("--workspace-dir", type=str, default=".", help="Workspace directory to monitor and snapshot")
    plan_p.add_argument("--provider", choices=["auto", "ollama", "mock"], default="auto", help="Model provider")
    plan_p.add_argument("--model", type=str, default=None, help="Model name")
    plan_p.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434", help="Ollama server URL")
    plan_p.add_argument("--json", action="store_true", help="Output plan or execution result as JSON")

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
    if getattr(args, "refresh", False) and not local_provider(provider):
        await provider.close()
        print("Research refresh requires a local model.", file=sys.stderr)
        return 1
    web = LiveResearch(args.search_provider) if getattr(args, "online", False) else None
    runner = ResearchMissionRunner(provider=provider, web=web)
    try:
        result = await runner.execute_mission(args.goal, max_steps=args.max_steps, refresh=getattr(args, "refresh", False))
    finally:
        await provider.close()

    print("=" * 70)
    print(f" MISSION REPORT: {result.mission_id}")
    print(f" Status: {result.status.value.upper()} | Duration: {result.duration_seconds:.2f}s")
    print("-" * 70)
    if result.web:
        print(render_web(result.web))
    if result.verification:
        print(render_evidence(result.verification))
        try:
            print(f"Verified memories saved: {await save_verified(result)}")
            if result.changes:
                print(result.changes.display())
        except Exception:
            print("Could not save verified memories. Check the data directory.", file=sys.stderr)
            return 1
    else:
        print(result.synthesis_report)
    print("=" * 70 + "\n")
    return 0 if result.status.value == "completed" else 1


def run_backup_command(args: argparse.Namespace) -> int:
    """Execute backup subcommand."""
    action = getattr(args, "backup_action", None)
    if action == "create":
        db_path = Path(args.db_path)
        backup_dir = Path(args.backup_dir)
        try:
            path = MemoryBackupManager.create_backup(db_path, backup_dir)
        except (OSError, sqlite3.Error, ValueError) as exc:
            print(f"[ERROR] Backup failed: {exc}", file=sys.stderr)
            return 1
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
    async def answer(question: str) -> None:
        result = await orchestrator.process_query(question, use_memory=not getattr(args, "no_recall", False))
        print(f"\nNova: {result['response']}\n")
        details = RecallReport.model_validate(result["recall"]).display()
        if details:
            print(f"Research memory\n{details}\n")

    try:
        await orchestrator.initialize()
        if getattr(args, "prompt", None):
            await answer(args.prompt)
        else:
            print(f"\n=== Project NOVA 2.0 Interactive Session (Model: {provider.model_name}) ===")
            print("Type 'exit' or 'quit' to end the session.\n")
            while True:
                try:
                    user_input = input("You > ").strip()
                    if not user_input or user_input.lower() in ("exit", "quit"):
                        break
                    await answer(user_input)
                except (KeyboardInterrupt, EOFError):
                    break
    finally:
        await orchestrator.shutdown()
        await provider.close()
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

    elif action == "search":
        from nova.search.providers import (
            SearchEngineManager,
            DuckDuckGoSearchProvider,
            SearXNGSearchProvider,
            MockSearchProvider,
        )
        from nova.search.crawler import RecursiveCitationCrawler
        from nova.search.synthesizer import MultiDocumentResearchSynthesizer

        query_str = getattr(args, "query", "").strip()
        if not query_str:
            print("[ERROR] Search query cannot be empty.", file=sys.stderr)
            return 1

        depth = getattr(args, "depth", 1)
        max_sources = getattr(args, "max_sources", 5)
        provider_choice = getattr(args, "provider", "auto")
        searxng_url = getattr(args, "searxng_url", "http://localhost:8080")
        generate_dossier = getattr(args, "dossier", False)
        output_dir = getattr(args, "output_dir", "data/research/dossiers")
        no_crawl = getattr(args, "no_crawl", False)
        as_json = getattr(args, "json", False)

        # Configure search provider
        if provider_choice == "duckduckgo":
            manager = SearchEngineManager(providers=[DuckDuckGoSearchProvider()])
        elif provider_choice == "searxng":
            manager = SearchEngineManager(providers=[SearXNGSearchProvider(base_url=searxng_url)])
        elif provider_choice == "mock":
            manager = SearchEngineManager(providers=[MockSearchProvider()])
        else:
            manager = SearchEngineManager()

        if not as_json:
            print(f"\n[NOVA WEB SEARCH] Searching for: '{query_str}' (Provider: {provider_choice})...")

        # Step 1: Execute search
        from nova.search.providers import SearchProviderError

        try:
            search_results = await manager.search(query=query_str, max_results=max_sources)
        except SearchProviderError:
            print("Search provider unavailable. No substitute results were used.", file=sys.stderr)
            return 1

        # Step 2: Crawl citations if depth > 0 and not no_crawl
        documents_for_synth: List[Dict[str, Any]] = []

        if depth > 0 and not no_crawl and search_results and provider_choice != "mock":
            if not as_json:
                print(f"[NOVA WEB SEARCH] Crawling citation graphs (depth={depth}, max_pages={max_sources})...")

            crawler = RecursiveCitationCrawler(db_path=db_path, max_depth=depth, max_pages=max_sources)
            for res in search_results[:max_sources]:
                try:
                    c_graph = await crawler.crawl_citation_graph(seed_url=res.url, max_depth=depth, max_pages=max_sources)
                    for node_url, node in c_graph.nodes.items():
                        documents_for_synth.append({
                            "url": node.url,
                            "title": node.title,
                            "cleaned_content": node.cleaned_content or "",
                            "snippet": res.snippet if node_url == res.url else "",
                            "content_hash": node.content_hash,
                        })
                except Exception as e:
                    documents_for_synth.append({
                        "url": res.url,
                        "title": res.title,
                        "snippet": res.snippet,
                        "content_hash": "",
                    })
        else:
            for res in search_results:
                documents_for_synth.append({
                    "url": res.url,
                    "title": res.title,
                    "snippet": res.snippet,
                    "content_hash": "",
                })

        # Step 3: Multi-document research synthesis
        synthesizer = MultiDocumentResearchSynthesizer(output_dir=output_dir)
        dossier = synthesizer.synthesize(query=query_str, documents=documents_for_synth)
        dossier_path: Optional[Path] = None
        if generate_dossier:
            dossier_path = synthesizer.save_dossier(dossier)

        # Step 4: Output
        if as_json:
            out_data = {
                "query": query_str,
                "search_results": [r.model_dump() for r in search_results],
                "crawled_nodes": len(documents_for_synth),
                "dossier": dossier.model_dump(),
                "dossier_path": str(dossier_path) if dossier_path else None,
            }
            print(json.dumps(out_data, indent=2, default=str))
        else:
            print("=" * 80)
            print(f" AUTONOMOUS WEB SEARCH & RESEARCH DOSSIER: '{query_str}'")
            print(f" Search Results: {len(search_results)} | Crawled Documents: {len(documents_for_synth)}")
            print("-" * 80)
            print(f"{'RANK':<5} | {'ENGINE':<12} | {'TITLE':<30} | {'URL'}")
            print("-" * 80)
            for r in search_results:
                print(f"{r.rank:<5} | {r.source_engine:<12} | {r.title[:28]:<30} | {r.url}")
            print("-" * 80)
            print("\nEXECUTIVE DOSSIER SUMMARY:")
            print(dossier.executive_summary)
            if dossier.consensus_points:
                print("\nCONSENSUS FINDINGS:")
                for cp in dossier.consensus_points:
                    print(f" * {cp.statement} (Confidence: {int(cp.confidence * 100)}%)")
            if dossier_path:
                print(f"\n[OK] Dossier report saved to: {dossier_path}")
            print("=" * 80 + "\n")

        return 0

    else:
        print("Please specify a web action: ingest, list, train, or search", file=sys.stderr)
        return 1


async def run_memory_command(args: argparse.Namespace) -> int:
    """Execute memory knowledge graph and truth maintenance subcommands."""
    from nova.memory.knowledge_graph import KnowledgeGraphStore
    from nova.memory.truth_maintenance import TruthMaintenanceEngine

    db_path = getattr(args, "db_path", "data/memory/nova_memory.db")
    action = getattr(args, "memory_action", None)
    if action == "history":
        from nova.memory.refresh import history
        try:
            print(json.dumps(await history(args.limit), indent=2, ensure_ascii=True))
            return 0
        except Exception:
            print("Could not read refresh history.", file=sys.stderr)
            return 1

    db_url = f"sqlite+aiosqlite:///{db_path}" if not str(db_path).startswith("sqlite") else str(db_path)
    kg_store = KnowledgeGraphStore(db_url=db_url)
    await kg_store.initialize()

    try:
        if action == "graph":
            entity_name = getattr(args, "entity", None)
            hops = getattr(args, "hops", 2)
            fmt = getattr(args, "format", "ascii")
            export_path = getattr(args, "export", None)

            if entity_name:
                subgraph = await kg_store.get_k_hop_neighborhood(entity_name=entity_name, max_hops=hops)
                if fmt == "json":
                    print(json.dumps(subgraph.model_dump(), indent=2, default=str))
                else:
                    print("=" * 80)
                    print(f" KNOWLEDGE GRAPH SUBGRAPH: '{entity_name}' (Hops: {hops})")
                    print(f" Total Entities: {len(subgraph.nodes)} | Total Relations: {len(subgraph.edges)}")
                    print("-" * 80)
                    if not subgraph.nodes:
                        print(f"[!] No active entities found matching '{entity_name}'.")
                    else:
                        print("ENTITIES:")
                        for n in subgraph.nodes:
                            alias_str = f" (aliases: {', '.join(n.aliases)})" if n.aliases else ""
                            print(f" * [{n.entity_type.upper()}] {n.name}{alias_str}")
                        print("\nRELATIONS:")
                        for e in subgraph.edges:
                            print(f" * {e.subject_name} --({e.predicate}, conf: {e.confidence:.2f})--> {e.object_name}")
                    print("=" * 80 + "\n")
            else:
                export_data = await kg_store.export_json()
                if fmt == "json":
                    print(json.dumps(export_data, indent=2, default=str))
                else:
                    print("=" * 80)
                    print(" AUTHORITATIVE KNOWLEDGE GRAPH SUMMARY")
                    print(f" Total Entities: {export_data['total_nodes']} | Total Relations: {export_data['total_edges']}")
                    print("-" * 80)
                    for edge in export_data["edges"][:25]:
                        print(f" * {edge['subject']} --({edge.get('predicate', 'rel')})--> {edge['object']}")
                    if len(export_data["edges"]) > 25:
                        print(f" ... and {len(export_data['edges']) - 25} more relations.")
                    print("=" * 80 + "\n")

            if export_path:
                if export_path.endswith(".graphml"):
                    await kg_store.export_graphml(export_path)
                else:
                    out_data = await kg_store.export_json()
                    Path(export_path).write_text(json.dumps(out_data, indent=2, default=str), encoding="utf-8")
                print(f"[OK] Graph exported successfully to: {export_path}")

            return 0

        elif action == "reconcile":
            dry_run = getattr(args, "dry_run", False)
            as_json = getattr(args, "json", False)

            tms = TruthMaintenanceEngine(kg_store=kg_store)
            conflicts = await tms.reconcile_all(dry_run=dry_run)

            if as_json:
                out = {
                    "dry_run": dry_run,
                    "conflicts_detected": len(conflicts),
                    "conflicts": [c.model_dump() for c in conflicts],
                    "revisions_applied": len(tms.revision_logs),
                }
                print(json.dumps(out, indent=2, default=str))
            else:
                print("=" * 80)
                mode_str = "DRY RUN AUDIT" if dry_run else "AUTOMATED BELIEF RECONCILIATION"
                print(f" TRUTH MAINTENANCE SYSTEM: {mode_str}")
                print(f" Conflicts Identified: {len(conflicts)}")
                print("-" * 80)
                if not conflicts:
                    print("[OK] Knowledge Graph is completely coherent. Zero belief contradictions detected.")
                else:
                    for c in conflicts:
                        print(f"[CONFLICT] Type: {c.conflict_type.value}")
                        print(f"  Old Belief: {c.existing_relation.subject_name} --({c.existing_relation.predicate})--> {c.existing_relation.object_name} (conf: {c.existing_relation.confidence:.2f})")
                        print(f"  New Fact:   {c.incoming_triplet.subject} --({c.incoming_triplet.predicate})--> {c.incoming_triplet.object} (conf: {c.incoming_triplet.confidence:.2f})")
                        print(f"  Action:     {c.recommended_action.value} -> {c.explanation}\n")
                print("=" * 80 + "\n")

            return 0

        elif action == "export":
            out_path = Path(args.output)
            fmt = getattr(args, "format", "json")
            if fmt == "graphml" or str(out_path).endswith(".graphml"):
                await kg_store.export_graphml(str(out_path))
            else:
                data = await kg_store.export_json()
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
            print(f"[OK] Exported Knowledge Graph to: {out_path}")
            return 0

        else:
            print("Please specify a memory action: graph, reconcile, or export", file=sys.stderr)
            return 1
    finally:
        await kg_store.close()


async def run_training_command(args: argparse.Namespace) -> int:
    """Execute training subcommand."""
    action = getattr(args, "training_action", None)
    if action == "dpo":
        from nova.metacognition.error_journal import ErrorCause, ErrorJournalEntry, ErrorJournalStore
        from nova.training.dpo_dataset import DPOPreferencePairGenerator
        from nova.training.dpo_trainer import DPOTrainer
        from nova.training.models import DPODatasetConfig, DPOTrainingConfig

        journal_path = Path(args.journal_path)
        journal = ErrorJournalStore()

        if journal_path.exists():
            try:
                data = json.loads(journal_path.read_text(encoding="utf-8"))
                for item in data:
                    journal.add_entry(ErrorJournalEntry.model_validate(item))
            except Exception as e:
                print(f"[WARNING] Could not load error journal from {journal_path}: {e}")

        # If journal is empty, seed a sample pair for verification
        if not journal.list_entries():
            journal.add_entry(
                ErrorJournalEntry(
                    context="Explain how Python GIL works and how to bypass it for CPU-bound tasks.",
                    wrong_answer="Python GIL cannot be bypassed. You must always use single-threaded synchronous code.",
                    corrected_answer="Python GIL (Global Interpreter Lock) prevents multiple native threads from executing Python bytecodes simultaneously. For CPU-bound tasks, you can bypass it using multiprocessing, ProcessPoolExecutor, C-extensions (releasing GIL with Py_BEGIN_ALLOW_THREADS), or alternative runtimes like PyPy/Mojo.",
                    cause=ErrorCause.FACTUAL_INCORRECTNESS,
                )
            )

        generator = DPOPreferencePairGenerator(config=DPODatasetConfig())
        pairs = generator.mine_from_error_journal(journal)

        config = DPOTrainingConfig(
            base_model_name_or_path=args.base_model,
            output_dir=args.output_dir,
            beta=args.beta,
            epochs=args.epochs,
            max_vram_gb=args.vram_limit,
        )
        trainer = DPOTrainer(config=config, output_dir=args.output_dir)
        metrics = trainer.train(pairs)
        out_dir, adapter_cfg = trainer.export_adapter("candidate_dpo_champion")

        if getattr(args, "json", False):
            out = {
                "pairs_mined": len(pairs),
                "epochs": args.epochs,
                "final_loss": metrics[-1].loss if metrics else 0.0,
                "final_reward_margin": metrics[-1].reward_margin if metrics else 0.0,
                "adapter_dir": str(out_dir),
                "adapter_config": adapter_cfg,
            }
            print(json.dumps(out, indent=2))
        else:
            print("=" * 80)
            print(" DIRECT PREFERENCE OPTIMIZATION (DPO) 4-BIT PIPELINE")
            print(f" Mined Preference Pairs: {len(pairs)}")
            print(f" Epochs: {args.epochs} | Beta: {args.beta} | VRAM Limit: {args.vram_limit:.1f} GB")
            print(f" Output Adapter: {out_dir}")
            if metrics:
                print(f" Final Loss: {metrics[-1].loss:.4f} | Reward Margin: {metrics[-1].reward_margin:.4f} | KL: {metrics[-1].kl_divergence:.4f}")
            print("=" * 80 + "\n")

        return 0
    else:
        print("Please specify a training action: dpo", file=sys.stderr)
        return 1


async def run_model_command(args: argparse.Namespace) -> int:
    """Execute model subcommand."""
    action = getattr(args, "model_action", None)
    if action == "hot-reload":
        from nova.training.hot_reloader import OllamaHotReloader
        from nova.training.models import ModelfileConfig

        config = ModelfileConfig(
            base_model=args.base_model,
            adapter_path=args.adapter_path,
            system_prompt=args.system_prompt,
        )
        reloader = OllamaHotReloader(base_url=args.ollama_url)
        try:
            res = await reloader.hot_reload(
                model_tag=args.model_tag,
                modelfile_config=config,
            )
            if getattr(args, "json", False):
                print(json.dumps(res.model_dump(), indent=2))
            else:
                if res.success:
                    print(f"[OK] Model tag '{res.model_tag}' hot-reloaded successfully into Ollama in {res.probe_latency_ms:.1f}ms.")
                else:
                    print(f"[ERROR] Hot-reload failed for '{res.model_tag}': {res.error}", file=sys.stderr)
            return 0 if res.success else 1
        finally:
            await reloader.close()

    elif action == "canary":
        from nova.training.canary_monitor import CanaryProbeMonitor
        from nova.training.model_registry import ModelRegistry

        canary_action = getattr(args, "canary_action", "status")
        if canary_action == "status":
            monitor = CanaryProbeMonitor(
                model_tag=args.model_tag,
                baseline_latency_ms=args.baseline_latency,
            )
            summary = monitor.get_summary()
            if getattr(args, "json", False):
                print(json.dumps(summary.model_dump(), indent=2))
            else:
                print("=" * 70)
                print(f" CANARY TELEMETRY STATUS: {summary.model_tag}")
                print(f" Status: {summary.status.upper()} | Probes: {summary.total_probes} | Error Rate: {summary.error_rate:.1%}")
                print(f" Avg Latency: {summary.avg_latency_ms:.1f}ms (Baseline: {summary.baseline_latency_ms:.1f}ms, Spike: {summary.latency_spike_pct:.1f}%)")
                print("=" * 70 + "\n")
            return 0

        elif canary_action == "probe":
            monitor = CanaryProbeMonitor(
                model_tag=args.model_tag,
                base_url=args.ollama_url,
            )
            try:
                metric = await monitor.run_probe(prompt=args.prompt)
                if getattr(args, "json", False):
                    print(json.dumps(metric.model_dump(), indent=2))
                else:
                    if not metric.error_occurred:
                        print(f"[OK] Canary probe on '{metric.model_tag}' succeeded in {metric.total_latency_ms:.1f}ms (TTFT: {metric.ttft_ms:.1f}ms, {metric.tokens_per_sec:.1f} tok/s).")
                    else:
                        print(f"[ERROR] Canary probe failed: {metric.error_message}", file=sys.stderr)
                return 0 if not metric.error_occurred else 1
            finally:
                await monitor.close()

        elif canary_action == "rollback":
            try:
                registry = ModelRegistry(registry_dir=args.registry_dir, champion_dir=args.champion_dir)
                restored = registry.rollback_champion(reason=args.reason, triggered_by="cli_operator")
                if getattr(args, "json", False):
                    print(json.dumps(restored.model_dump(), indent=2, default=str))
                else:
                    print(f"[OK] Successfully rolled back champion to version '{restored.version}' (model: '{restored.model_id}').")
                return 0
            except Exception as e:
                print(f"[ERROR] Rollback failed: {e}", file=sys.stderr)
                return 1
        else:
            print("Please specify a canary action: status, probe, or rollback", file=sys.stderr)
            return 1
    else:
        print("Please specify a model action: hot-reload or canary", file=sys.stderr)
        return 1


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 0

    if args.command == "maintenance":
        from nova.cli.maintenance import run_maintenance
        try:
            return asyncio.run(run_maintenance(args))
        except KeyboardInterrupt:
            return 130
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
    elif args.command == "memory":
        return asyncio.run(run_memory_command(args))
    elif args.command == "training":
        return asyncio.run(run_training_command(args))
    elif args.command == "model":
        return asyncio.run(run_model_command(args))
    elif args.command == "learning":
        from nova.cli.learning_cmd import run_learning_command
        return run_learning_command(args)
    elif args.command == "doctor":
        from nova.cli.doctor_cmd import run_doctor_command
        return run_doctor_command(args)
    elif args.command == "plan":
        from nova.cli.plan_cmd import run_plan_command
        provider = resolve_model_provider(args)
        return asyncio.run(run_plan_command(args, provider=provider))
    elif args.command == "serve":
        import uvicorn
        from nova.api.app import create_app
        app = create_app(provider=resolve_model_provider(args),
                         web_engine=args.search_provider if args.enable_web_research else None)
        uvicorn.run(app, host=args.host, port=args.port)
        return 0
    elif args.command in ("dashboard", "ui"):
        from nova.cli.dashboard_cmd import handle_dashboard_command
        return handle_dashboard_command(args)
    else:
        parser.print_help()
        return 1



if __name__ == "__main__":
    sys.exit(main())

