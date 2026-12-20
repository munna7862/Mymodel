"""CLI command for launching the Project NOVA Web GUI Dashboard & Telemetry Visualizer."""

from __future__ import annotations

import argparse
import sys
import threading
import time
import webbrowser
from typing import Optional

from nova.api.app import create_app
from nova.search.live import Engine
from nova.model.provider import ModelProvider


def launch_web_dashboard(
    host: str = "127.0.0.1",
    port: int = 8000,
    open_browser: bool = True,
    provider: Optional[ModelProvider] = None,
    identity_path: Optional[str] = None,
    web_engine: Engine | None = None,
) -> int:
    """Start Uvicorn ASGI server hosting the Web GUI Dashboard and FastAPI backend."""
    try:
        import uvicorn  # type: ignore
    except ImportError:
        print("[ERROR] 'uvicorn' is required to launch the web dashboard. Install with `pip install uvicorn`.", file=sys.stderr)
        return 1

    app = create_app(provider=provider, identity_path=identity_path, web_engine=web_engine)

    dashboard_url = f"http://{host}:{port}/dashboard"
    print(f"\n========================================================")
    print(f"[*] Project NOVA 2.0 - Web GUI Dashboard & Mission Center")
    print(f"========================================================")
    print(f"[*] Dashboard URL:       {dashboard_url}")
    print(f"[*] REST API Docs:       http://{host}:{port}/docs")
    print(f"[*] WebSocket Stream:    ws://{host}:{port}/ws/live")
    print(f"[*] Host Architecture:   {host}:{port}")
    print(f"========================================================\n")

    if open_browser:
        def _open_delayed() -> None:
            time.sleep(1.2)
            try:
                webbrowser.open(dashboard_url)
            except Exception:
                pass

        threading.Thread(target=_open_delayed, daemon=True).start()

    try:
        # Avoid stalled compressed WebSocket frames in local Chromium clients.
        uvicorn.run(app, host=host, port=port, log_level="info", ws_per_message_deflate=False)
        return 0
    except KeyboardInterrupt:
        print("\n[*] Dashboard server stopped cleanly by user.")
        return 0
    except Exception as e:
        print(f"[ERROR] Failed to run dashboard server: {e}", file=sys.stderr)
        return 1


def handle_dashboard_command(args: argparse.Namespace) -> int:
    """CLI handler for `nova dashboard` / `nova ui`."""
    host = getattr(args, "host", "127.0.0.1")
    port = getattr(args, "port", 8000)
    no_browser = getattr(args, "no_browser", False)

    from nova.cli.main import resolve_model_provider
    provider = resolve_model_provider(args)

    return launch_web_dashboard(
        host=host,
        port=port,
        open_browser=not no_browser,
        provider=provider,
        web_engine=args.search_provider if getattr(args, "enable_web_research", False) else None,
    )

