# Sprint 20: Unified Interactive Orchestrator, Live Research Missions & Production Dashboard

## Sprint Metadata
- **Phase:** Phase 13 (Production Orchestrator & Live Interactive Dashboard)
- **Sprint Goal:** Integrate the complete cognitive architecture into a unified interactive runtime, providing live research mission execution, rich real-time terminal/web dashboard, and production CLI tooling.

---

## User Stories & Acceptance Criteria

### Story 20.1: Unified Interactive Orchestrator & Telemetry Stream
- **Description:** Implement a central runtime orchestrator coordinating all cognitive subsystems (Memory, Thought, Dreams, Sequential Roles, Model Providers, Sandboxed Tools, and Governor).
- **Acceptance Criteria:**
  - `NovaOrchestrator` provides unified entrypoints for user interaction, background autonomous thought, and multi-agent debate.
  - Event streaming bus publishing real-time telemetry events (`thought_step`, `agent_role_turn`, `tool_execution`, `memory_consolidation`, `training_event`).
  - Graceful shutdown and signal handling ensuring no memory corruption.

### Story 20.2: Autonomous Long-Horizon Research Mission Runner
- **Description:** Implement high-level research goal dispatcher executing end-to-end multi-step missions.
- **Acceptance Criteria:**
  - `ResearchMissionRunner` accepts complex research goals, plans sub-tasks, delegates to `SequentialCognitiveSystem` with tool access.
  - Generates comprehensive synthesis reports with source provenance.
  - Automatic knowledge extraction to episodic & semantic memory.
  - Auto-detection of uncertainties/contradictions logged to Error Journal and curated into candidate training samples.

### Story 20.3: Production Interactive Dashboard (Terminal TUI + FastAPI WebSocket)
- **Description:** Provide human-in-the-loop visibility into internal cognitive states and real-time operations.
- **Acceptance Criteria:**
  - FastAPI `/api/v1/ws/telemetry` endpoint streaming live events.
  - Rich Terminal UI (`Rich`/`Textual` based or ANSI-styled monitor) showing active cognitive role, memory stats, VRAM/GPU governor metrics, and tool audit logs.
  - Interactive interactive chat loop with tool call approvals and stream rendering.

### Story 20.4: Production CLI Entrypoints & Database Utilities
- **Description:** Provide robust command-line tooling for starting services, running missions, and database maintenance.
- **Acceptance Criteria:**
  - Unified CLI entrypoints: `nova serve`, `nova mission "<goal>"`, `nova chat`, `nova status`, `nova backup`.
  - Atomic database backup and restore utility for SQLite memory and model adapter registry.
  - Comprehensive health check verification across all components.

---

## Definition of Done (DoD)
- [ ] Pre-Development Test Cases Catalog committed to `docs/testing/test_cases_catalog_sprint_20.md`.
- [ ] Production implementation adhering to `dev-coding-standards` and strict type safety.
- [ ] Security audit verifying input sanitization, WebSocket rate limits, and sandboxed mission boundaries.
- [ ] 100% green test pass rate on unit and integration test suites without regressions.
- [ ] Quadruple-review sign-offs completed (SDET, Dev Architect, Security Officer, Product Owner).
- [ ] Documentation, API contracts, and PR artifact committed.
