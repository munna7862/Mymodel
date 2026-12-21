# Project NOVA — Consolidated Master Tracker (Sprints 00–55)

**Repository:** `munna7862/Mymodel` · **Base commit before Sprint 54:** `f962c19` (`main`)

| Range / Sprint | Summary | PR / Status |
| --- | --- | --- |
| Sprints 00–27 | Core agent, identity, API, SQLite/vector memory, knowledge graph, verification, thoughts/dreams, multi-agent roles, curation, simulated QLoRA/DPO, resource governor, registry, sandboxed tools, web research, ReAct planner, web dashboard | Merged (through [PR #33](https://github.com/munna7862/Mymodel/pull/33)) |
| Sprints 28–37 | Reliability fixes, evidence-based research, live autonomous research, verified/semantic recall, knowledge refresh, maintenance scheduler, online gap discovery, 135M LoRA pilot & source-order bias diagnostics | Merged ([PR #36](https://github.com/munna7862/Mymodel/pull/36)–[PR #45](https://github.com/munna7862/Mymodel/pull/45)) |
| Sprints 38–47 | Frozen evidence benchmark ([#47](https://github.com/munna7862/Mymodel/pull/47)), controlled LoRA ([#50](https://github.com/munna7862/Mymodel/pull/50)), guarded 3B QLoRA preflight/runner ([#52](https://github.com/munna7862/Mymodel/pull/52)), independent eval records ([#49](https://github.com/munna7862/Mymodel/pull/49)), promotion controls ([#48](https://github.com/munna7862/Mymodel/pull/48)), opt-in learning consent & ledger ([#51](https://github.com/munna7862/Mymodel/pull/51)), lock doctor ([#54](https://github.com/munna7862/Mymodel/pull/54)), 135M replay ([#57](https://github.com/munna7862/Mymodel/pull/57)), approved base profiles ([#56](https://github.com/munna7862/Mymodel/pull/56)), offline learning dry run ([#55](https://github.com/munna7862/Mymodel/pull/55)) | Merged (`dd93337`–`4e6be1e`) |
| Bugfix (PII) | Stop card PII pattern matching inside UUIDs (`fix/pii-card-uuid-false-positive`) | Merged ([PR #53](https://github.com/munna7862/Mymodel/pull/53), `52edfa5`) |
| Sprint 51 | Recovery stabilization (lock cleanup, registry repair, rollback journal, UUID/card redaction, unavailable battery telemetry) | Merged ([PR #58](https://github.com/munna7862/Mymodel/pull/58), `29911af`) |
| Qwen 3B GPU enablement | FP16 autocast fix ([#60](https://github.com/munna7862/Mymodel/pull/60), `bc9207b`), pinned `qwen2.5-3b` profile ([#61](https://github.com/munna7862/Mymodel/pull/61), `62a5d81`), guarded NF4 evaluation ([#62](https://github.com/munna7862/Mymodel/pull/62), `584f419`) | Merged |
| Sprint 53 | Balanced paired-family 3B QLoRA runner, full 384-row validation selection, per-slice regression gates, learning curves & comparison reports (`train53.py`, `train53_cuda.py`) | Merged ([PR #63](https://github.com/munna7862/Mymodel/pull/63), `0af89bd`) |
| Sprint 49 | Shared test helpers (`tests/helpers/`) & AST-based cross-test-module isolation guard | Merged ([PR #64](https://github.com/munna7862/Mymodel/pull/64), `59fb2b9`) |
| Sprint 48 | Replay approved base profiles (`--snapshot`) and guarded NF4 records (`--nf4`) with `nf4_source_sha256` drift checks | Merged ([PR #65](https://github.com/munna7862/Mymodel/pull/65), `9283873`) |
| Sprint 50 | Read-only `nova doctor check` (orphan pointer detection, direct schema validation, parent/leaf/lock symlink checks, full ledger validation, no content echo) | Merged ([PR #66](https://github.com/munna7862/Mymodel/pull/66), `5822cfc`) |
| Sprint 52 | Read-only `nova learning audit` and append-only consent history (`<consent_path>.history.jsonl`, omitting `granted_by`) | Merged ([PR #67](https://github.com/munna7862/Mymodel/pull/67), `f962c19`) |
| Sprint 54 | Final master tracker consolidation, `README.md` refresh, and end-to-end verification | Merged ([PR #68](https://github.com/munna7862/Mymodel/pull/68), `7b280e6`) |
| Sprint 55 | Fail-fast NF4/baseline validation in `train53`/`train53_cuda`, Sprint 40 12-row data audit, corrected RTX 3050 runbook | In review ([PR #69](https://github.com/munna7862/Mymodel/pull/69)) |

### Manual RTX 3050 Hardware Sweep Readiness (Sprint 53)

- **Snapshot verification (`train40`):** `status: "snapshot_verified"` for `Qwen/Qwen2.5-3B-Instruct` (`aa8e72537993ba99e69dfaafa59ed015b17504d1`, `3,085,938,688` params)
- **Adapter CUDA environment (`experiments/adapter/.venv`):** Provisioned offline from local Codex `uv` cache (28 packages) and verified: `torch 2.7.1+cu126` (`cuda True`), `transformers 4.57.6`, `peft 0.18.1`, `bitsandbytes 0.48.2` (via `PYTHONPATH`), `safetensors 0.8.0`.
- **Live GPU telemetry observed:** `NVIDIA GeForce RTX 3050 6GB Laptop GPU`, driver `591.66`, `5,077 MiB` free VRAM of `6,144 MiB`, `31°C`, `146,121 MiB` free disk
- **Remaining local blockers before running `train53 run`:**
  1. AC power connected (`power_plugged=False`, `68%` battery during power cut).
  2. Free host RAM from `5,567 MiB` to `>= 6,144 MiB` (`MIN_RAM` guard threshold; target `>= 7,500 MiB`).
- **Commands:** See [`docs/testing/qa_review_sprint_53.md`](docs/testing/qa_review_sprint_53.md) for the verified `PYTHONPATH` sweep, `compare`, and post-selection held-out `evaluate --nf4` + `replay --nf4` commands. Only evaluate the single validation-selected winner on held-out `test_ood` / `test_iid`.
- **Workspace hygiene note:** Live `nova doctor check` flagged the pre-existing orphan `models/champion/active_champion.json` (no `models/registry/registry_manifest.json`), and live `nova learning audit --json` surfaced 4 legacy simulated candidates (2 with missing directories).

---

# Sprint 27: Modern Web GUI Dashboard, Live Cognitive Graph & Mission Command Center

## Sprint Metadata
- **Phase:** Phase 19 (Universal Real-Time Web GUI Dashboard & Mission Telemetry Visualizer)
- **Sprint:** Sprint 27
- **Goal:** Build a modern, high-aesthetic Single-Page Application (SPA) Web Dashboard for Project NOVA, featuring real-time WebSocket cognitive stream visualization, interactive 2D knowledge graph exploration, live RTX 3050 hardware telemetry gauges, training loss charts, and web-based mission controls.
- **Active Branch:** `feature/sprint-27-web-gui-dashboard-and-telemetry`
- **Pull Request:** [#33 (feat(ui): Sprint 27 - Modern Web GUI Dashboard, Live Cognitive Graph & Mission Command Center)](https://github.com/munna7862/Mymodel/pull/33)
- **Status:** COMPLETED & SIGNED OFF

---

## Sprint Task Breakdown & Execution Status

### Phase 1: Sprint Kickoff & Planning (Scrum Master)
- [x] Create feature branch `feature/sprint-27-web-gui-dashboard-and-telemetry`
- [x] Review Sprint 27 Master Plan in `planning/sprints/sprint_27_phase_19_modern_web_gui_dashboard_and_telemetry.md`
- [x] Initialize central sprint tracker `task.md` with granular stories, components, and acceptance criteria
- [x] Formally hand off sprint execution to SDET Architect for Pre-Development Test Cases Catalog

### Phase 2: Pre-Development Test Cases Catalog (SDET Architect)
- [x] Draft `docs/testing/test_cases_catalog_sprint_27.md` covering:
  - **Story 27.1: Single-Page Application (SPA) Web Architecture & Design System:**
    - Static file serving from `src/nova/ui/web/` under `/dashboard` and `/static`.
    - Modern dark-mode glassmorphic design system, typography, responsive layouts, zero heavy build dependencies.
    - SPA routing fallback and HTML5 structure.
  - **Story 27.2: Real-Time Cognitive Stream & WebSocket Live Bridge:**
    - Bi-directional `/ws/live` stream with auto-reconnect, ping/pong heartbeat, and error recovery.
    - Category filtering (Thoughts, Critiques, Dreams, Verifications, Ingestions, Plans).
    - Client-side Markdown rendering and token streaming.
  - **Story 27.3: Interactive 2D Knowledge Graph & Memory Explorer:**
    - Force-directed Canvas/SVG graph rendering with dynamic entity nodes and semantic relationship edges.
    - Node selection inspector displaying attributes, temporal validity, confidence score, and provenance.
    - Real-time search/filter and cluster exploration.
  - **Story 27.4: Hardware Telemetry, Loss Curves & Mission Command Center:**
    - Hardware telemetry REST & WebSocket streaming (VRAM, GPU temp, RAM, CPU).
    - Dynamic training loss / perplexity live charts.
    - Mission command center: mission launch, step-by-step DAG progress tracker, pause/stop controls.
  - **Story 27.5: CLI Web Dashboard Launcher (`nova dashboard` / `nova ui`):**
    - CLI options `--port`, `--host`, `--open`, `--mock` for local browser launch.
- [x] Hand over verified Test Cases Catalog to Dev Architect / Senior SDE

### Phase 3: Production Implementation (Dev Architect & Senior SDE)
- [x] **Story 27.1: Single-Page Application (SPA) Web Architecture & Design System**
  - [x] Implement `src/nova/ui/web/index.html` (Modern multi-view SPA structure with glassmorphic cards, navigation sidebar/header, stream view, graph view, telemetry view, mission view).
  - [x] Implement `src/nova/ui/web/css/dashboard.css` (Premium CSS3 design system, custom HSL palettes, neon accents, blur backdrops, responsive grid, micro-animations).
  - [x] Implement `src/nova/ui/web/js/app.js` (App state management, tab routing, notifications, modal management).
- [x] **Story 27.2: Real-Time Cognitive Stream & WebSocket Live Bridge**
  - [x] Implement `src/nova/ui/web/js/websocket_client.js` (Robust WebSocket client with auto-reconnect, exponential backoff, heartbeat).
  - [x] Implement `src/nova/ui/web/js/cognitive_stream.js` (Stream visualizer with category tags, Markdown parser, live autoscroll).
  - [x] Implement `/ws/live` WebSocket endpoint in `src/nova/api/websocket.py` to stream agent thoughts, dreams, and actions in real-time.
- [x] **Story 27.3: Interactive 2D Knowledge Graph & Memory Explorer**
  - [x] Implement `src/nova/ui/web/js/knowledge_graph.js` (Canvas force-directed graph engine, node repulsion, spring physics, zoom/pan, node inspector modal).
  - [x] Implement REST endpoints `/api/v1/graph`, `/api/v1/graph/search`, and `/api/v1/graph/node/{id}` in `src/nova/api/routes.py`.
- [x] **Story 27.4: Hardware Telemetry, Loss Curves & Mission Command Center**
  - [x] Implement `src/nova/ui/web/js/telemetry.js` (Hardware metric gauges, live canvas training loss charts, history buffers).
  - [x] Implement `src/nova/ui/web/js/mission_control.js` (Mission launch form, DAG progress monitor, mission control buttons).
  - [x] Implement REST endpoints `/api/v1/telemetry/hardware`, `/api/v1/missions`, `/api/v1/missions/{mission_id}`, `/api/v1/missions/{mission_id}/stop`, `/api/v1/training/metrics` in `src/nova/api/routes.py`.
- [x] **Story 27.5: FastAPI Web Mounting & CLI Integration**
  - [x] Mount static directories and HTML fallback routes in `src/nova/api/app.py`.
  - [x] Implement `src/nova/cli/dashboard_cmd.py` and register `nova dashboard` / `nova ui` in `src/nova/cli/main.py`.
- [x] **Technical Documentation & Dev Review**
  - [x] Draft `docs/api/api_contracts_sprint_27.md` and `docs/architecture/web_gui_dashboard_and_telemetry.md`.
  - [x] Conduct **Dev Technical Code Acceptance Review** adhering to `dev-coding-standards`.

### Phase 4: Security & AI Safety Audit (Security & AI Safety Officer)
- [x] Audit XSS sanitization in client-side Markdown rendering and dynamic DOM injection.
- [x] Audit WebSocket authentication, rate limiting, and CORS headers.
- [x] Audit hardware telemetry exposure and mission command execution permissions.
- [x] Document audit findings in `docs/security/security_audit_sprint_27.md` and issue security clearance.

### Phase 5: Test Automation & Quality Gate (SDET Architect)
- [x] Implement unit tests for web routes, static serving, telemetry endpoints, and graph endpoints (`test_web_gui_routes.py`, `test_web_gui_static.py`).
- [x] Implement WebSocket live stream tests and client protocol tests (`test_live_websocket.py`).
- [x] Implement CLI dashboard command unit tests (`test_cli_dashboard.py`).
- [x] Implement integration tests for full dashboard flow (`test_dashboard_full_flow.py`).
- [x] Verify 100% test pass rate across entire repository test suite without regressions (608 passed, 0 failed).
- [x] Conduct formal **Test Automation Quality Gate Review** and produce `docs/testing/qa_review_sprint_27.md`.

### Phase 6: Product & UX Acceptance Review (Product Owner)
- [x] Validate all User Stories (27.1 - 27.5) against Definition of Done:
  - SPA web dashboard with modern dark glassmorphism aesthetic.
  - Real-time cognitive stream with auto-reconnecting WebSocket.
  - Interactive 2D knowledge graph explorer with node inspector and search.
  - Hardware telemetry gauges, training loss curves, and mission command center.
  - CLI `nova dashboard` command with auto-launch browser option.
  - 100% green test report across entire test suite (608 passed, 0 failed).
- [x] Authorize sprint release and submit review: `docs/product/po_acceptance_review_sprint_27.md`.

### Phase 7: DevOps Release & PR Packaging (DevOps Engineer)
- [x] Generate sprint PR description in `docs/pull_requests/pull_request_sprint_27.md`.
- [x] Verify clean git state with atomic conventional commit messages.
- [x] Push `feature/sprint-27-web-gui-dashboard-and-telemetry` branch to remote origin.
- [x] Submit GitHub Pull Request [#33](https://github.com/munna7862/Mymodel/pull/33) for merge authorization.

---

## Sprint Review Comments & Refinement Loop

| # | Reviewer Role | Target Role | Comment / Issue Description | Resolution Status |
|---|---|---|---|---|
| 1 | Scrum Master | SDET Architect | Sprint 27 kicked off on branch `feature/sprint-27-web-gui-dashboard-and-telemetry`. Central tracker initialized in `task.md`. Please draft Pre-Development Test Cases Catalog in `docs/testing/test_cases_catalog_sprint_27.md`. | RESOLVED — Test Cases Catalog committed. |
| 2 | SDET Architect | Dev Architect | Test Cases Catalog verified and committed in `docs/testing/test_cases_catalog_sprint_27.md`. Ready for production implementation of Stories 27.1 through 27.5. | RESOLVED — Production implementation and Dev Technical Code Acceptance Review PASSED. |
| 3 | Dev Architect | Security Officer | Production implementation complete (`dashboard.css`, `index.html`, vanilla JS modules, `routes.py`, `schemas.py`, `websocket.py`, `app.py`, `dashboard_cmd.py`, `main.py`, docs). Ready for Security & AI Safety Audit. | RESOLVED — Security audit passed with 0 vulnerabilities. |
| 4 | Security Officer | SDET Architect | Security audit complete (0 vulnerabilities found). XSS sanitization, OWASP security headers, and WebSocket validation verified. Handing off for QA test suite execution. | RESOLVED — Test suite implemented. |
| 5 | SDET Architect | Product Owner | 100% green test report delivered (25/25 sprint tests passed, 608/608 total repository tests passed, 0 failures). Handing over for Product & UX Acceptance Review. | RESOLVED — Product Owner review approved. |
| 6 | Product Owner | DevOps Engineer | Sprint 27 features approved and release authorized. Cleared for PR packaging, atomic conventional commits, and remote push. | RESOLVED — PR documentation generated. |
| 7 | DevOps Engineer | Human PO | Sprint 27 release packaging complete, all 608 tests green, PR #33 opened on GitHub, ready for human review and merge. | RESOLVED — Complete sprint signed off. |

---

## Definition of Done (DoD) Checklist
- [x] Pre-Development Test Cases Catalog committed to `docs/testing/test_cases_catalog_sprint_27.md`.
- [x] All 5 User Stories (27.1 to 27.5) fully implemented and type-checked with strict Pydantic schemas.
- [x] Security & Safety Audit completed with 0 vulnerabilities and XSS/CSP defenses verified.
- [x] 100% test pass rate across unit and integration suites without regressions (608 passed, 0 failed).
- [x] Quadruple-review sign-offs completed (SDET Quality Gate, Dev Tech Review, Security Audit, PO Acceptance).
- [x] Feature branch pushed to remote with formal PR #33 opened on GitHub.

## Sprint 28 — Reliability

[Plan and test catalog](planning/sprints/sprint_28_plan.md) · [Review](docs/reviews/nova-review-0d70ed6.md)

- [x] Verify clean installation and mock startup.
- [x] Protect workspace and SQLite recovery.
- [x] Correct mission status, provider selection and evidence reporting.
- [x] Replace dashboard sample state and run non-hardware checks.

### Sprint review comments and refinement loop

- [Engineering] Recovery tests reproduced deletion of unchanged files and loss of the live path on a failed rename. The new checks pass with shared scan scope and staged replacement.
- [Quality] Fixed expectations that awarded high confidence to unsupported mock output. Unverified research samples now fail the default training gate.
- [QA] Clean Python 3.12 install and mock startup passed. The non-hardware suite recorded 619 passes, 8 hardware exclusions and 4 warnings. All nine original regression checks passed independently.
- [Release] [PR #36](https://github.com/munna7862/Mymodel/pull/36) is open for review. Live GPU and Ollama validation remain outstanding.

## Sprint Review Comments & Refinement Loop

- [Engineering review] -> [Development]: Align CLI tool roots with snapshots, surface incomplete recovery and reject unusable SQLite backups. Test consecutive backups and failed baseline reads.
- [Engineering review] -> [Development]: Isolate mission state and event history between app instances and preserve explicit model tags.
- [Engineering review] -> [Development]: Search full indexed chunks before truncating excerpts and cover short technical terms.

### Follow-up verification

All nine additional cases failed on the original PR head and passed after the fixes. The dashboard integration test now checks the terminal WebSocket event, mock label and saved report. The full local suite recorded 628 passes, 8 hardware exclusions and 4 deprecation warnings. See [the follow-up tests](tests/integration/test_pr36_boundaries.py).

## Sprint 29 | Evidence-based research

- [x] Define stories and success criteria in planning/sprints/sprint_29_plan.md.
- [x] Catalogue tests, then implement retrieval metadata, claim checks and bounded revision.
- [x] Enforce memory and training eligibility and expose evidence on all mission surfaces.
- [x] Complete technical, security, automation and UX reviews and submit [PR #37](https://github.com/munna7862/Mymodel/pull/37).

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Reject malformed trailing references after periods and detect auxiliary negation. Preserve numbered subjects, split Markdown paragraphs and hold tentative or imperative statements for review.
- [Security Officer] -> [Senior SDE]: Bind quotes to evidence and targets to lineage. Reject sensitive research data before curation and route the standalone dataset exporter through the same gate.
- [Product Owner] -> [Senior SDE]: Keep a mission in progress during memory finalization so dashboard polling receives the final outcome.
- [Product Owner] -> [Senior SDE]: The mission grid overflowed a 929 px viewport. Stack the panels at narrow widths and rerun the dashboard check.

### Sprint 29 review outcome

The independent reviewer approved the technical and security changes at dbc7086. QA and product checks passed after the responsive layout fix. Both local runs passed 683 tests with eight hardware exclusions. The [acceptance report](docs/testing/qa_review_sprint_29.md) records the warning follow-up, labelled cases and dashboard check. Await human merge of [PR #37](https://github.com/munna7862/Mymodel/pull/37).

## Sprint 30 | Autonomous live research

- [x] Define Sprint 30 stories and acceptance criteria.
- [x] Catalogue cases and write failing tests for online mission boundaries.
- [x] Implement bounded live retrieval, adaptive queries and claim verification.
- [x] Connect CLI, API and dashboard with explicit consent and progress.
- [x] Benchmark, independently review, run tests and submit [PR #38](https://github.com/munna7862/Mymodel/pull/38).

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Recheck the draft with newly fetched evidence before revision so new conflicts cannot disappear. Mark pending page and query visits cancelled on stop.
- [Security Officer] -> [Senior SDE]: Require network permissions on both supplied policies. Honor robots wildcard exclusions and disallow rules even after a broader allow rule.
- [Dev Architect] -> [Senior SDE]: Copy cached tool results before expanding them to avoid passing web sources between missions.

### Sprint 30 review outcome

The independent reviewer approved the final implementation through 169a113. The full non-hardware suite passed 734 tests. See [QA and benchmark results](docs/testing/qa_review_sprint_30.md) for provider availability, fixture coverage and browser checks. [PR #38](https://github.com/munna7862/Mymodel/pull/38) awaits human merge.

## Sprint 31 | Long-term memory and conversational recall

- [x] Define the plan and acceptance criteria.
- [x] Catalogue recall cases and establish failing tests.
- [x] Add shared verified memory selection and freshness checks.
- [x] Integrate chat surfaces, source details and opt-out.
- [x] Review, test, verify the dashboard and open [PR #39](https://github.com/munna7862/Mymodel/pull/39).

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Ignore common question words and require meaningful topic overlap. Prevent unrelated topic changes from inheriting the previous question. Preserve time sensitivity across genuine follow-ups and degrade gracefully on malformed dates.
- [Security Officer] -> [Senior SDE]: Reject control characters in source paths before rendering. Cancel HTTP fallback when aborting chat, prevent late responses and clear state after disconnects.
- [Security Officer] -> [Senior SDE]: Reject C1 and directional controls in the claim as well as the source path. Exercise both prompt generation and display.
- [Product Owner] -> [Senior SDE]: A browser socket can open without delivering any frames. Use HTTP immediately until the server confirms readiness. Recheck reconnection and streaming with and without a confirmation.

### Sprint 31 review outcome

The independent technical and security reviewer approved the implementation through f03dc8e. The Node chat regression and 764 Python tests passed with eight hardware exclusions. The [acceptance report](docs/testing/qa_review_sprint_31.md) covers the browser HTTP fallback and the separate live WebSocket check. [PR #39](https://github.com/munna7862/Mymodel/pull/39) awaits human merge.

## Sprint 32 | Semantic memory and intelligent retrieval

- [x] Plan the sprint against merged PR #39.
- [x] Catalogue and reproduce retrieval gaps.
- [x] Implement offline concept ranking and explain matches.
- [x] Review, benchmark, verify chat surfaces and open [PR #40](https://github.com/munna7862/Mymodel/pull/40).

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Require subject coverage when fuel or electricity predicates match unrelated topics. Ignore filler in questions. Count literal coverage per phrase and avoid short aliases inside longer words before the SQL candidate limit.
- [Security Officer] -> [Senior SDE]: Check acronym conflicts in both directions when another query term anchors the expanded name.
- [Security Officer] -> [Senior SDE]: Derive acronym conflicts from verified candidates so lowercase queries cannot favor either side.

### Sprint 32 review outcome

Independent technical and security reviews approved 19bad08. All 778 non-hardware tests passed. The [QA report](docs/testing/qa_review_sprint_32.md) records the comparison, browser check and limitations. [PR #40](https://github.com/munna7862/Mymodel/pull/40) awaits human merge.

## Sprint 33 | Adaptive knowledge refresh and self-correction

- [x] Confirm merged PR #40 and define the sprint plan.
- [x] Catalogue and reproduce refresh gaps.
- [x] Implement conservative revisions and history.
- [x] Connect CLI, mission API and dashboard controls.
- [x] Review, verify and submit [PR #41](https://github.com/munna7862/Mymodel/pull/41).

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Do not mistake mission identifiers or changing time qualifiers for updated quantities. Keep both sides of a pending dispute withheld on time-sensitive queries.
- [Security Officer] -> [Senior SDE]: Protect refresh records on list, detail and stop. Keep private refresh goals and summaries out of the live broadcast and reject remote generation.
- [Dev Architect] -> [Senior SDE]: Keep audit entries from early Sprint 33 builds readable when a reason list is absent.

### Sprint 33 review outcome

Independent technical and security reviews approved b782c56. All 798 non-hardware tests passed. See the [QA report](docs/testing/qa_review_sprint_33.md) for browser, evidence, privacy and rollback checks. [PR #41](https://github.com/munna7862/Mymodel/pull/41) awaits human merge.

## Sprint 34 | Autonomous knowledge maintenance

- [x] Confirm merged PR #41 and define acceptance.
- [x] Catalogue and test scheduling and safety boundaries.
- [x] Implement priority planning, governed refresh and durable reporting.
- [x] Connect CLI and dashboard.
- [x] Review, verify and submit [PR #42](https://github.com/munna7862/Mymodel/pull/42).

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Detect disputes across normalized claims and distinct goals before applying age limits. Preserve both IDs and the higher importance. Sanitize database failures on CLI preview.
- [Security Officer] -> [Senior SDE]: Exclude unsafe evidence URLs and refuse explicitly cloud-tagged models before reserving an attempt.
- [SDET Architect] -> [Senior SDE]: The full regression emitted intermittent SQLite thread warnings. Close in-memory knowledge graph stores before their fixture event loops finish and rerun with thread exceptions treated as failures.

### Sprint 34 review outcome

Independent technical and security reviews approved f648747. The strict regression passed 814 tests with eight hardware exclusions. The [QA report](docs/testing/qa_review_sprint_34.md) covers the scheduler, browser check and limitations. [PR #42](https://github.com/munna7862/Mymodel/pull/42) awaits human merge.

## Sprint 35 | Autonomous online research and knowledge gap discovery

- [x] Confirm merged PR #42 and define acceptance.
- [x] Catalogue and demonstrate unanswered research gaps.
- [x] Implement scoped online scheduling and verified discovery.
- [x] Connect CLI and dashboard.
- [x] Review, verify and submit [PR #43](https://github.com/munna7862/Mymodel/pull/43).

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Withhold publication if counterevidence requests fail or budgets prevent the second search. Check concept aliases for contradictions while preserving exact citations.
- [Security Officer] -> [Senior SDE]: Keep chat handoffs private even when refresh is unchecked. Guard local model, origin, list, detail, stop and event access.
- [SDET Architect] -> [Senior SDE]: Exercise the public model setter and use the original source URLs to distinguish a correction from a dispute.
- [Dev Architect] -> [Senior SDE]: Distinguish the fallback after an empty search from a challenge to existing evidence. Withhold publication when only the fallback found sources.

### Sprint 35 review outcome

Independent technical and security reviews approved `345b191`. The strict regression passed 830 tests with eight hardware exclusions. The [QA report](docs/testing/qa_review_sprint_35.md) covers product acceptance, evidence controls and limitations. [PR #43](https://github.com/munna7862/Mymodel/pull/43) awaits human merge.

## Sprint 36 | Measured LoRA training pilot

- [x] Confirm merged PR #43 and define acceptance.
- [x] Specify offline tests and the paired benchmark.
- [x] Train, reload and compare an isolated adapter under resource limits.
- [x] Review, verify and submit [PR #44](https://github.com/munna7862/Mymodel/pull/44).

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Measure peak allocation separately on the paired evaluations. Retain the whole-run reservation peak across resets.
- [Product Owner] -> [Senior SDE]: Keep the candidate isolated. It selected A on every held-out question and failed all six abstention cases.

### Sprint 36 review outcome

Independent technical and security reviews approved `8c94955`. The [QA report](docs/testing/qa_review_sprint_36.md) documents the real GPU trial, 841 passing tests and the decision against promotion. [PR #44](https://github.com/munna7862/Mymodel/pull/44) awaits human merge.

## Sprint 37 | Learning diagnostics and source-order bias

- [x] Confirm PR #44 and plan the experiment.
- [x] Catalogue and test balanced counterfactuals and split isolation.
- [x] Measure bias, memorize the small set and compare training configurations.
- [x] Verify the reloaded candidate on fresh questions.
- [x] Review, verify and submit [PR #45](https://github.com/munna7862/Mymodel/pull/45).

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Report correctness in both orders alongside consistency. Distinguish B-matrix norms from effective updates.
- [SDET Architect] -> [Senior SDE]: Log resource failures and release the worker's idle memory between loads after two guarded stops. Preserve all thresholds.
- [Product Owner] -> [Senior SDE]: Probe same-subject distractors before judging generalization. Retain the adapter for experiments only because it always picked B in this condition.

### Sprint 37 review outcome

Independent technical and security reviews approved `d6324f2`. The [QA report](docs/testing/qa_review_sprint_37.md) records the GPU comparison, additional transfer probes, 845 passing tests and limitations. [PR #45](https://github.com/munna7862/Mymodel/pull/45) awaits human merge.

## Sprint 51 — Recovery and training safeguards

Track the [plan](planning/sprints/sprint_51_plan.md) on `bugfix/stabilize-recovery`.
- [x] Test and correct lock cleanup, registry repair and rollback.
- [x] Check card redaction and unavailable battery telemetry.
- [x] Run regression suite and check GPU prerequisites.

Implementation and safety review complete. The Linux run passed 1,125 non-hardware tests and the chat UI test. Eight hardware tests were excluded. CUDA training remains pending on the laptop. The cloud host lacks NVIDIA telemetry and a verified local 3B snapshot.

[Pull request #58](https://github.com/munna7862/Mymodel/pull/58) is open for review.

## Sprint Review Comments & Refinement Loop

- [Reviewer] -> [Developer] P1. Validate the recovery journal before restoring the champion.
- [Reviewer] -> [Developer] P2. Exclude complete UUIDs before scanning for cards.
- [Reviewer] -> [Developer] P3. Respect battery thresholds even with optional AC.
- [Reviewer] -> [Developer] PR #60. Separate CPU test coverage from manual CUDA evidence and identify the revision used for each check.
- [Reviewer] -> [Developer] PR #60. Document unscaled FP16 gradient risks and test that slicing and FP32 conversion happen after autocast exits.

## Sprint 53 — Balanced 3B QLoRA training and regression prevention

Track the [plan](planning/sprints/sprint_53_plan.md) and [QA review](docs/testing/qa_review_sprint_53.md) on `feature/sprint-53-balanced-3b-training` ([PR #63](https://github.com/munna7862/Mymodel/pull/63)).
- [x] Author Sprint 53 plan and [test cases catalog](docs/testing/test_cases_catalog_sprint_53.md).
- [x] Implement pure-Python `experiments/adapter/train53.py` (paired 4-slice balanced schedules, warmup+cosine LR, full 384-row validation, regression gates, ranking, Markdown reporting, `plan`/`compare`/`run` CLI).
- [x] Implement guarded CUDA runner `experiments/adapter/train53_cuda.py` (`GradScaler`, family gradient accumulation, optional `--baseline-validation` reuse, 32-row stratified reload check).
- [x] Keep `train40_cuda.py` and `nf4.py` untouched; verify `LORA_CONFIG` passes `nf4._check_adapter`.
- [x] Pass offline CPU tests (`95 passed, 2 skipped, 35 subtests passed in 8.74s`) and `train53 plan --steps 48 --lr 1e-4`.
- [ ] Run guarded 24 / 48 / 96-step sweep and `compare` manually on the RTX 3050 laptop.

## Sprint Review Comments & Refinement Loop

- [Dev Architect] -> [Senior SDE]: Pure-Python/CUDA split is clean, reuses Sprint 40 guards and `nf4`-compatible `LORA_CONFIG`, leaves `train40_cuda.py` and `nf4.py` untouched. **APPROVED**
- [Security Officer] -> [Senior SDE]: No network/cloud calls, no new dependencies, snapshot/output containment reused, path-free Markdown output, no-clobber writes, `heldout_used: false`, `promotion_allowed: false`. **APPROVED**
- [SDET Architect] -> [Senior SDE]: All 13 test cases covered; `95 passed, 2 skipped, 35 subtests passed`; `plan` CLI confirmed exact 1:1:1 `A:B:N` and slice balance. **APPROVED**
- [Product Owner] -> [Senior SDE]: Directly targets the 12-step `missing` regression (−93.75 pp) and `A`-bias with validation-only selection and per-slice regression gates. **APPROVED**

## Sprint 49 — Shared test fixtures and test isolation

Track the [plan](planning/sprints/sprint_49_plan.md) and [QA review](docs/testing/qa_review_sprint_49.md) on `feature/sprint-49-shared-test-fixtures` ([PR #64](https://github.com/munna7862/Mymodel/pull/64)).
- [x] Author Sprint 49 plan and [test cases catalog](docs/testing/test_cases_catalog_sprint_49.md).
- [x] Create shared helper package `tests/helpers/` (`__init__.py`, `evaluation.py`, `training.py`).
- [x] Refactor all 7 test modules to remove cross-test-module imports.
- [x] Add AST-based isolation guard `tests/unit/test_sprint_49_test_isolation.py`.
- [x] Run full non-hardware suite (`1159 passed, 4 skipped, 8 deselected, 5 warnings, 35 subtests passed in 81.91s` after R1 fixes).
- [x] Complete 2 rounds of independent PR review (R1 `CHANGES_REQUESTED` → resolved; R2 `APPROVED`), verify green CI, and merge.

## Sprint Review Comments & Refinement Loop

- [Reviewer R1] -> [Developer]: Medium. Scan all `*.py` under `tests/`, tighten `find_cross_test_imports()` scoping/false positives and detect literal dynamic imports (`importlib.import_module` / `__import__`). RESOLVED — updated guard and test coverage.
- [Reviewer R1] -> [Developer]: Medium. Replace mutable default arguments in `tests/helpers/evaluation.py` with `None` sentinels and defensive copies. RESOLVED — updated `run()` and `snapshot()`.
- [Reviewer R1] -> [Developer]: Medium. Remove 13 newly unused imports across `test_sprint_41`, `test_sprint_42`, `test_sprint_46`, and `test_training_scheduler`. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Link PR #64 in `task.md` and record Security/PO sign-offs in QA doc (`AGENTS.md` §4/§5). RESOLVED.
- [Reviewer R1] -> [Developer]: Low. Directly test `clock=` override and use `pytest.approx(0.1)` in `test_sprint_49_test_isolation.py`. RESOLVED.
- [Reviewer R2] -> [Developer]: **APPROVED** (0 Critical/High/Medium; 4 Low non-blocking notes logged on PR #64).

## Sprint 48 — Base-profile and NF4 evaluation replay

Track the [plan](planning/sprints/sprint_48_plan.md) and [QA review](docs/testing/qa_review_sprint_48.md) on `feature/sprint-48-profile-replay-nf4` ([PR #65](https://github.com/munna7862/Mymodel/pull/65)).
- [x] Author Sprint 48 plan and [test cases catalog](docs/testing/test_cases_catalog_sprint_48.md).
- [x] Extend `experiments/adapter/replay.py` with `--snapshot DIR` (approved profiles) and `--nf4` (strictly matched guarded NF4 replay).
- [x] Update `docs/testing/sprint_45_replay.md` and `tests/unit/test_sprint_45_replay.py`.
- [x] Add `tests/unit/test_sprint_48_profile_replay.py` using `tests.helpers.evaluation` (zero cross-test imports).
- [x] Run full non-hardware suite (`1182 passed, 4 skipped, 8 deselected, 5 warnings, 35 subtests passed in 86.08s` after R1 fixes).
- [x] Complete 2 rounds of independent PR review (R1 `CHANGES_REQUESTED` → resolved; R2 `APPROVED`), verify green CI, and merge.

## Sprint Review Comments & Refinement Loop

- [Reviewer R1] -> [Developer]: High. Verify local `nf4.py` SHA-256 against `runtime.nf4_source_sha256` before loading and verify returned `quantization`/`nf4_source_sha256`. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Run `verify_record()` before `base_profile()`, use `.get(split)` defensively. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Cover base-only + adapter NF4 replay, real snapshot validation/tamper, drift, wrong tokens, mismatch, network `--snapshot`, non-`qwen2.5-3b` NF4 refusal, `nf4.MODE` parity, and exact refusal messages. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Link PR #65 in `task.md`, log Sprint 48 review loop, and align sign-offs in `qa_review_sprint_48.md`. RESOLVED.
- [Reviewer R1] -> [Developer]: Low. Document `--snapshot`/`--nf4` examples, no-lock concurrency, `os.environ` behavior, and disk-check quirk in `docs/testing/sprint_45_replay.md`. RESOLVED.
- [Reviewer R2] -> [Developer]: **APPROVED** (0 Critical/High/Medium; 4 Low non-blocking notes logged on PR #65).

## Sprint 50 — Read-only `nova doctor check`

Track the [plan](planning/sprints/sprint_50_plan.md) and [QA review](docs/testing/qa_review_sprint_50.md) on `feature/sprint-50-doctor-check-final` ([PR #66](https://github.com/munna7862/Mymodel/pull/66)).
- [x] Author Sprint 50 plan and [test cases catalog](docs/testing/test_cases_catalog_sprint_50.md).
- [x] Implement strictly read-only `src/nova/doctor_check.py` (orphan pointer detection, direct manifest/pointer validation, symlink checks, ledger required-field & aware-timestamp checks, single consent read).
- [x] Wire `nova doctor check` in `src/nova/cli/doctor_cmd.py`.
- [x] Add `tests/unit/test_sprint_50_doctor_check.py` using `tests.helpers.evaluation` (zero cross-test imports).
- [x] Run full non-hardware suite (`1194 passed, 5 skipped, 8 deselected, 5 warnings, 35 subtests passed in 87.83s` after R1 fixes) and verify live workspace check (`EXIT=1`, orphan pointer detected).
- [x] Complete 2 rounds of independent PR review (R1 + R2 fixes resolved), verify green CI, and merge.

## Sprint Review Comments & Refinement Loop

- [Reviewer R1] -> [Developer]: Medium. Add symlink checks on `registry_dir`, `champion_dir`, `dataset_dir`, and lock files before `inspect_lock()`. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Drop `granted_by` echo, avoid echoing unvalidated `active`, and catch `RunRecordError` separately from `ValueError`. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Handle `OSError` on `records_dir.iterdir()`, check `consent_path.is_file()`, and handle concurrent deletion cleanly. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Validate `training_start.consent_version` + string list elements, `outcome` fields from `TrainingScheduler._audit()`, duplicate JSON keys, and `utcoffset() is not None`. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Check `version.version == active`, `version.status == ACTIVE`, `run_id` 24-hex prefix without `--dataset-dir`, and validate `--dataset-dir` even when `evaluations/` is empty. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Expand test coverage for all catalog gaps (field mismatch, missing `champion_dir`, expired consent, `--json` exit `0`, symlinks, `outcome`, `training_start`, `PermissionError`, directory consent, bad `--dataset-dir`, non-echo of `granted_by`, `>5` truncation). RESOLVED.
- [Reviewer R1] -> [Developer]: Medium/Low. Link PR #66 in `task.md`, log review loop, report `MAX_GRANT`/invalid duration consent as `problem`, and align QA wording. RESOLVED.
- [Reviewer R2] -> [Developer]: Medium M-1 + Low L-1..L-4. Add `parent.is_symlink()` checks in `_locks()`, `_ledger()`, and `_consent()`; symlink-check `dataset_dir/*.json`; remove dead `ConsentStore` import; enforce non-negative `outcome` counts and `dropped_samples: dict[str, int]`; add naive-timestamp, overlong-consent, and parent-symlink tests. RESOLVED.

## Sprint 52 — Read-only `nova learning audit` and consent history

Track the [plan](planning/sprints/sprint_52_plan.md) and [QA review](docs/testing/qa_review_sprint_52.md) on `feature/sprint-52-learning-audit` ([PR #67](https://github.com/munna7862/Mymodel/pull/67)).
- [x] Author Sprint 52 plan and [test cases catalog](docs/testing/test_cases_catalog_sprint_52.md).
- [x] Add append-only `<consent_path>.history.jsonl` event log (without `granted_by`) to `ConsentStore` under lock.
- [x] Implement strictly read-only `src/nova/learning_audit.py` (consent history, 24h limits, attempts/outcomes, candidate lineage, evaluation evidence, strict candidate index reading, symlink & duplicate-key protection).
- [x] Wire `nova learning audit` in `src/nova/cli/learning_cmd.py`.
- [x] Add `tests/unit/test_sprint_52_learning_audit.py` using `tests.helpers.evaluation` (zero cross-test imports).
- [x] Run full non-hardware suite (`1199 passed, 5 skipped, 8 deselected, 5 warnings, 35 subtests passed in 87.94s` after R1 fixes) and live `nova learning audit --json` check.
- [x] Complete 2 rounds of independent PR review (R1 + R2 fixes resolved), verify green CI, and merge.

## Sprint Review Comments & Refinement Loop

- [Reviewer R1] -> [Developer]: High. Validate optional `granted` fields in `.history.jsonl` and validate evaluation record structure even when `dataset_dir is None`. RESOLVED.
- [Reviewer R1] -> [Developer]: High. Preflight `history_path` and `history_path.parent` symlinks/regular-file check before `_write()` in `ConsentStore`. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium. Harden `_safe_adapter_digest()` containment + intermediate symlink checks, add `.parent.is_symlink()` on `candidates_dir`/`registry_dir`/`dataset_dir`, align 24h claim window + `remaining_cycles_24h=0` when disabled, sanitize `outcome.reasons` to structured codes. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium/Low. Expand tests for all R1 gaps, sort attempts by parsed aware `datetime`, reject naive `now`, flag duplicate `attempt_id` claims, remove unused `import json`, expand `format_learning_audit()`, and link PR #67 in `task.md`. RESOLVED.
- [Reviewer R2] -> [Developer]: Medium M-1/M-2 + Low L-1..L-4. Walk unresolved adapter path components relative to `root` before `resolve()`; map symlink `ArtifactIntegrityError` to `"symlink"` (flagged in `issues`); allowlist known reason codes; import `CAP_WINDOW`/`MAX_GRANT`; validate `evaluator`/NF4 fields when `dataset_dir is None`; add M-1/M-2, UNC, duplicate claim, and cross-offset sorting tests. RESOLVED.

## Sprint 54 — Project consolidation & documentation refresh

Track the [plan](planning/sprints/sprint_54_plan.md) on `feature/sprint-54-project-consolidation` ([PR #68](https://github.com/munna7862/Mymodel/pull/68)).
- [x] Prepend consolidated master tracker table (Sprints 00–54) with merged PR links and live RTX 3050 preflight note in `task.md`.
- [x] Refresh `README.md` status and CLI table for Sprints 38–53 (`nova learning`, `nova doctor`, `run_record.py`, `train40`, `train53`, `nf4`, `replay`).
- [x] Run final end-to-end verification (`1200 passed, 5 skipped, 8 deselected, 5 warnings, 35 subtests passed in 89.03s`, `nova status`, `nova doctor check`, `nova learning audit`, `train53 plan`, `train40` snapshot preflight).
- [x] Complete 2 rounds of independent PR review (R1 `CHANGES_REQUESTED` → resolved; R2 `APPROVED`), verify green CI, and merge.

## Sprint Review Comments & Refinement Loop

- [Reviewer R1] -> [Developer]: Medium. Split PR #53 (`52edfa5`) out of the Sprints 38–47 range (`dd93337–4e6be1e`), add `planning/sprints/sprint_54_plan.md`, link PR #68 in `task.md`, and log Sprint 54 refinement loop. RESOLVED.
- [Reviewer R1] -> [Developer]: Low. Note `bitsandbytes` is absent from `experiments/adapter/pyproject.toml`, clarify `train53` live sweep pending and `train40.py` default preflight vs `--run`, align `nova doctor` order, and attribute `src/nova/evaluation/run_record.py`. RESOLVED.
- [Reviewer R2] -> [Developer]: **APPROVED** (35/35 relative links valid, all PR/SHA/CLI facts verified, docs-only diff).

## Sprint 55 — Sprint 53 baseline hardening, root-cause audit & RTX 3050 runbook

Track the [plan](planning/sprints/sprint_55_plan.md) on `feature/sprint-55-train53-hardening-and-runbook` ([PR #69](https://github.com/munna7862/Mymodel/pull/69)).
- [x] Author Sprint 55 plan (`planning/sprints/sprint_55_plan.md`).
- [x] Harden `train53_cuda.py:_load_baseline_validation()` (snapshot, `nf4.MODE`, strict key presence, inner field types/ranges/choice sums) and `train53.py:compare_candidates()` (reject blank/padded/invalid/mismatched `quantization`, propagate `quantization` to comparison JSON/Markdown).
- [x] Record Sprint 40 12-row data audit, measured NF4 eval timings, corrected `PYTHONPATH` runbook, and `replay.py` Python 3.11/3.12 `pydantic_core` ABI constraint in `docs/testing/qa_review_sprint_53.md`.
- [x] Add unit tests in `tests/unit/test_sprint53_balanced_training.py` and refresh `task.md`.
- [ ] Complete Round 2 independent review and verify green GitHub Actions CI on PR #69.

## Sprint Review Comments & Refinement Loop

- [Reviewer R1] -> [Developer]: Medium M-1. Use key presence (`"baseline_validation" in data`) instead of truthiness `or` so explicit empty/null `baseline_validation` never falls back to trained `validation`. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium M-2. Validate inner numeric/dict fields (`overall.accuracy`, `by_slice[k].accuracy`, `ab_skew`, `max_choice_share`, `choice_counts` summing to `384`) in `_load_baseline_validation()`. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium M-3. Reject empty, whitespace-only, or padded `quantization` strings in `compare_candidates()`. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium M-4. Update `task.md` header to `Sprints 00–55`, link PR #69, and add Sprint 55 checklist and review loop. RESOLVED.
- [Reviewer R1] -> [Developer]: Medium M-5. Expand unit tests in `test_sprint53_balanced_training.py` for M-1–M-3 edge cases. RESOLVED.
- [Reviewer R1] -> [Developer]: Low L-1..L-5. Propagate `quantization` into comparison output, reuse `nf4.MODE`, label pre-Sprint-55 test count and external local JSON provenance, and mention `BNB_DIR` in the `# 0.` `uv sync` comment. RESOLVED.
