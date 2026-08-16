# Phase 19 Architecture Plan: Universal Real-Time Web GUI Dashboard & Mission Telemetry Visualizer

## Overview & Goal
Build a modern, high-aesthetic Single-Page Application (SPA) Web Dashboard for Project NOVA, featuring real-time WebSocket cognitive stream visualization, interactive 2D knowledge graph exploration, live RTX 3050 hardware telemetry gauges, training loss charts, and web-based mission controls.

---

## Technical Challenges & Architecture Guardrails

1. **Lightweight, Zero-Bloat SPA:** Premium UI served directly from FastAPI without heavy npm/webpack toolchains, using native ES modules and vanilla CSS design tokens.
2. **High-Performance Cognitive Streaming:** Low-latency rendering of live WebSocket events (thoughts, critiques, dreams, memory insertions) without browser UI freezing.
3. **Interactive Knowledge Graph Visualization:** Scalable 2D node-link graph rendering with force simulation, search, and entity inspection.
4. **Hardware & Training Telemetry:** Real-time polling and WebSocket broadcast of GPU VRAM, temperature, and QLoRA/DPO training loss curves.

---

## Sprint Mapping & Deliverables

| Sprint | Focus Area | Core Deliverables | Estimated Effort |
|---|---|---|---|
| **Sprint 27** | **Modern Web GUI Dashboard & Telemetry Visualizer** | - SPA Web Architecture & CSS Design System<br>- Real-time WebSocket Cognitive Stream<br>- Interactive 2D Knowledge Graph Explorer<br>- Hardware Telemetry & Mission Control UI | 5–6 Days |

---

## Component Architecture

```mermaid
flowchart TD
    API[FastAPI Backend /app.py] --> STATIC[Static Asset Server /dashboard]
    API --> WS[/ws/live WebSocket Feed]
    
    subgraph SPA ["Web GUI Dashboard (src/nova/ui/web/)"]
        UI_MAIN[App Shell & Modern Dark Theme]
        STREAM[Cognitive Stream Component]
        KG_VIS[Interactive 2D Graph Visualizer]
        TELEM[Hardware VRAM / Temp Gauges]
        MISSION[Mission Control Console]
    end

    WS --> STREAM
    WS --> TELEM
    API -->|REST /api/v1/graph| KG_VIS
    MISSION -->|REST /api/v1/mission| API
```
