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
