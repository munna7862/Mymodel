# Pull Request: Sprint 20 - Unified Interactive Orchestrator, Live Research Missions & Production Dashboard

## Title
`feat(orchestrator): Sprint 20 - Unified Interactive Orchestrator, Live Research Missions & Production Dashboard`

## Description
This Pull Request delivers Phase 13 / Sprint 20 of Project NOVA 2.0, unifying all cognitive subsystems (Memory, Model Provider, Thought, Dreams, Sequential Roles, Sandboxed Tools, and Scheduler Governor) into an end-to-end interactive runtime.

### Summary of Changes
1. **Unified Runtime Orchestrator (`src/nova/orchestrator/runner.py`):**
   - Central `NovaOrchestrator` managing system lifecycle, query processing with memory retrieval, model generation, tool checks, and sequential agent pipeline execution.
   - Asynchronous `EventBus` (`src/nova/orchestrator/events.py`) streaming structured `TelemetryEvent` objects across 8 categorical event types with subscriber error isolation.
2. **Autonomous Long-Horizon Research Mission Runner (`src/nova/orchestrator/mission.py`):**
   - `ResearchMissionRunner` deconstructing complex research prompts into structured `MissionPlan` steps (background gathering, critical analysis, simulation/empirical validation, and synthesis).
   - Sandboxed tool invocation via `ToolRegistry` and `ToolPolicyEngine`.
   - Automatic knowledge consolidation into semantic SQLite memory, uncertainty logging to `ErrorJournalStore`, and candidate sample curation into `CandidateCollector`.
3. **Interactive Terminal HUD & WebSocket Telemetry (`src/nova/ui/`, `src/nova/api/`):**
   - `TerminalDashboard` rendering ANSI status monitor frames with active persona, memory status, GPU/VRAM telemetry, and recent events.
   - `/api/v1/ws/telemetry` endpoint streaming real-time JSON events to frontend dashboards.
4. **Production CLI Tooling & Atomic Backup Manager (`src/nova/cli/`, `src/nova/memory/backup.py`):**
   - Unified `nova` CLI entrypoints (`nova status`, `nova mission`, `nova chat`, `nova backup`, `nova serve`).
   - `MemoryBackupManager` providing atomic SQLite backups and SHA-256 cryptographic verification.

---

## Test & Verification Evidence
- **Repository Test Suite:** `442` collected $\rightarrow$ **`435 passed`**, **`7 skipped`** (hardware/live Ollama tests), **`0 failed`** (100% green pass rate).
- **Execution Time:** ~40.27s

---

## Multi-Persona Quality Gate Sign-Offs
- [x] **SDET Architect:** Pre-development test catalog and 100% green test execution certified (`docs/testing/qa_review_sprint_20.md`).
- [x] **Dev Architect:** Technical code acceptance review passed adhering to `dev-coding-standards` (`docs/architecture/unified_orchestrator_and_dashboard.md`).
- [x] **Security & AI Safety Officer:** WebSocket rate/queue bounds, sandbox boundaries, and SHA-256 backup integrity certified (`docs/security/security_audit_sprint_20.md`).
- [x] **Product Owner:** All 4 User Stories (20.1 to 20.4) verified and release authorized (`docs/product/po_acceptance_review_sprint_20.md`).
