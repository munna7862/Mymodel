# Sprint 27: Modern Web GUI Dashboard, Live Cognitive Graph & Mission Command Center

## Sprint Metadata
- **Phase:** Phase 19 (Universal Real-Time Web GUI Dashboard & Mission Telemetry Visualizer)
- **Sprint Goal:** Build a modern, high-aesthetic Single-Page Application (SPA) Web Dashboard for Project NOVA, featuring real-time WebSocket cognitive stream visualization, interactive 2D knowledge graph exploration, live RTX 3050 hardware telemetry gauges, training loss charts, and web-based mission controls.

---

## User Stories & Acceptance Criteria

### Story 27.1: Single-Page Application (SPA) Web Architecture & Design System
- **Description:** Implement a lightweight, zero-bloat modern Single-Page Application (HTML5, Vanilla CSS3, JavaScript) served directly by FastAPI.
- **Acceptance Criteria:**
  - Modern, premium dark-mode aesthetic with glassmorphism, tailored HSL color palettes, responsive desktop layout, and clean typography.
  - Zero external heavy npm build dependencies; vanilla JavaScript modules and CSS design system served from `src/nova/ui/web/`.
  - FastAPI static file mounting and fallback routing under `/dashboard` and `/`.

### Story 27.2: Real-Time Cognitive Stream & WebSocket Live Bridge
- **Description:** Visualize live thought loops, metacognitive reflections, dream simulations, and mission events in real time.
- **Acceptance Criteria:**
  - Connects to `/ws/live` with automatic reconnection and heartbeat ping/pong.
  - Live streaming cognitive log feed with category filtering (Thoughts, Critiques, Dreams, Verifications, Ingestions).
  - Rich Markdown rendering for responses, research reports, and mathematical notation.

### Story 27.3: Interactive 2D Knowledge Graph & Memory Explorer
- **Description:** Visual interactive graph interface allowing users to explore entity nodes, semantic relationships, and memory clusters.
- **Acceptance Criteria:**
  - Canvas/SVG force-directed graph renderer displaying entities as nodes and relationships as directed edges.
  - Node click inspector showing entity attributes, temporal validity, confidence score, and raw memory provenance.
  - Search bar to highlight and focus on specific concepts or relation subgraphs.

### Story 27.4: Hardware Telemetry, Loss Curves & Mission Command Center
- **Description:** Real-time hardware telemetry gauges, training curves, and web-based mission launch controls.
- **Acceptance Criteria:**
  - Live dials for RTX 3050 VRAM utilization (MB / GB), GPU temperature (°C), and system RAM.
  - Training loss and validation perplexity charts updated live during QLoRA/DPO training runs.
  - Interactive Mission Command Center: Form to launch autonomous research missions (`nova mission`) with live progress steps and stop/pause controls.

---

## Definition of Done (DoD)
- [ ] Pre-Development Test Cases Catalog committed to `docs/testing/test_cases_catalog_sprint_27.md`.
- [ ] Production implementation adhering to `dev-coding-standards` and web design aesthetic guidelines.
- [ ] Security audit verifying WebSocket authentication, CORS isolation, and XSS sanitization on rendered HTML/Markdown.
- [ ] 100% green test pass rate on unit and integration test suites without regressions.
- [ ] Quadruple-review sign-offs completed (SDET, Dev Architect, Security Officer, Product Owner).
- [ ] Documentation, API contracts, and PR artifact committed.
