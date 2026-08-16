# Architecture: Modern Web GUI Dashboard, Live Cognitive Graph & Mission Command Center

## 1. Overview & Architectural Goals

The Project NOVA Web GUI Dashboard provides a modern, high-aesthetic, zero-bloat Single Page Application (SPA) interface directly served by FastAPI. It unifies real-time cognitive introspection, force-directed 2D knowledge graph navigation, hardware telemetry (RTX 3050 VRAM, thermals, RAM, CPU), training convergence visualizers, and web-based autonomous ReAct mission planning.

```mermaid
graph TD
    Client[Web Browser SPA / Modern GUI] -->|HTTP / REST| API[FastAPI Server Engine]
    Client -->|WebSocket /ws/live| LiveHub[LiveBroadcastHub]
    Client -->|WebSocket /api/v1/ws/chat| ChatHandler[WS Chat Streamer]

    subgraph Backend Core
        API --> GraphService[Knowledge Graph / Memory]
        API --> TelemetryService[Hardware & Training Telemetry]
        API --> MissionManager[Mission DAG Runner]
        LiveHub --> EventQueue[Event Ring Buffer]
    end

    subgraph Web Frontend UI
        Client --> StreamView[Live Cognitive Stream Viewer]
        Client --> GraphView[2D Force-Directed Canvas Graph]
        Client --> TelemetryView[Telemetry Dials & Loss Spline Chart]
        Client --> MissionView[Mission Control & DAG Progress]
    end
```

## 2. Key Subsystems

### 2.1 SPA Web Architecture & Design System
- Served statically from `src/nova/ui/web/` without external npm build complexity.
- Dark-mode glassmorphic aesthetics with neon accents (`#38bdf8`, `#a855f7`, `#10b981`, `#f59e0b`), smooth cubic bezier transitions, and `backdrop-filter: blur(16px)`.

### 2.2 Live Cognitive Stream & WebSocket Live Bridge (`/ws/live`)
- `LiveBroadcastHub` supports real-time multi-client fan-out with category filtering (Thoughts, Critiques, Dreams, Verifications, Missions).
- Ring buffer history preservation (default 100 events) so newly connected clients receive recent context instantly.
- Automatic ping/pong heartbeat and latency tracking.

### 2.3 Interactive 2D Knowledge Graph Explorer
- High-performance HTML5 Canvas physics engine implementing Euler integration, Coulomb node repulsion, and Hooke spring forces.
- Direct interaction model: drag-and-drop nodes, zoom, pan, search filtering, and node inspector modal detailing temporal validity, confidence, and provenance.

### 2.4 Hardware Telemetry & Convergence Visualizer
- PyTorch CUDA GPU introspection for RTX 3050 VRAM usage, temperature monitoring, and RAM/CPU utilization.
- Real-time training loss and validation perplexity curves rendered using 2D Canvas spline interpolation.

### 2.5 Mission Command Center
- Web-based interface to trigger ReAct DAG planning with live step progression, intermediate tool outputs, and cancel/stop controls.
