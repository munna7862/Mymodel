"""Terminal UI and HUD Monitor for Project NOVA Orchestrator."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional


class TerminalDashboard:
    """Renders formatted ASCII/ANSI terminal HUD displaying real-time cognitive metrics."""

    def __init__(self, title: str = "PROJECT NOVA 2.0 // AUTONOMOUS COGNITIVE RUNTIME") -> None:
        self.title = title

    def render_frame(
        self,
        status: Dict[str, Any],
        recent_events: Optional[List[Dict[str, Any]]] = None,
        active_role: str = "Idle",
        gpu_telemetry: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Render a single dashboard frame as a formatted text block."""
        recent_events = recent_events or []
        hardware = " [HARDWARE] GPU telemetry unavailable"
        vram = " [VRAM] Unavailable"
        if gpu_telemetry:
            hardware = (
                f" [HARDWARE] GPU: {gpu_telemetry.get('device', 'Unknown')} | "
                f"Temp: {gpu_telemetry.get('temp_c', 'N/A')}C | Util: {gpu_telemetry.get('gpu_util_pct', 'N/A')}%"
            )
            total = gpu_telemetry.get("vram_total_mb")
            used = gpu_telemetry.get("vram_used_mb")
            if total and used is not None:
                pct = int(100 * used / total)
                bar = ("#" * (pct // 5)).ljust(20, "-")
                vram = f" [VRAM] [{bar}] {used}MB / {total}MB ({pct}%)"

        lines = [
            "=" * 78,
            f"  {self.title}",
            "=" * 78,
            f" [STATUS] State: {'RUNNING' if status.get('running') else 'INITIALIZING'} | Model: {status.get('model_name', 'Dolphin-3B')} | Uptime: {int(status.get('uptime_seconds', 0))}s",
            hardware,
            vram,
            "-" * 78,
            f" [COGNITIVE STACK] Active Persona: [{active_role.upper()}]",
            f"  - Memory Engine: {'CONNECTED' if status.get('memory_attached') else 'STANDALONE'}",
            f"  - Registered Tools: {status.get('tools_registered', 0)} capabilities active",
            f"  - Telemetry Events: {status.get('events_recorded', 0)} recorded",
            "-" * 78,
            " [RECENT TELEMETRY STREAM]",
        ]

        if not recent_events:
            lines.append("  (No recent events recorded)")
        else:
            for ev in recent_events[-5:]:
                etype = ev.get("event_type", "event")
                src = ev.get("source_component", "core")
                ts = ev.get("timestamp", "")[-8:]
                lines.append(f"  [{ts}] [{src}] {etype}")

        lines.append("=" * 78)
        return "\n".join(lines)

    def print_dashboard(
        self,
        status: Dict[str, Any],
        recent_events: Optional[List[Dict[str, Any]]] = None,
        active_role: str = "Idle",
        gpu_telemetry: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Print rendered frame to terminal."""
        output = self.render_frame(status, recent_events, active_role, gpu_telemetry)
        print(output)
