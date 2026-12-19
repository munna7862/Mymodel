# Project NOVA 2.0 engineering review

**Reviewed revision** [`0d70ed6`](https://github.com/munna7862/Mymodel/commit/0d70ed6dad27f5982b7049551f65d6b17132c47a) on `main`

**Overall assessment** 6.5/10 · Research prototype

NOVA has a modular Python codebase and broad test coverage. The most urgent risks are data loss during recovery and incorrect claims of research success. A rollback removed an unchanged workflow file in a disposable workspace. In a separate test, the dashboard reported a completed research mission after all five model calls failed.

**First priority** — Restore clean installation, protect existing files and databases, and make mission status reflect actual execution. Until the recovery defects are fixed, use disposable workspaces for rollback experiments and keep independent copies of valuable data.

## Evidence and scope

The review covered the CLI, API, dashboard, model providers, memory, tool execution, research orchestration, training interfaces and tests. All observations refer to the revision above. Suggested changes and sprint numbers are proposals.

| Check | Result on Windows with Python 3.12 |
| --- | --- |
| Startup using only locked dependencies | Failed while importing SQLAlchemy, even with the mock provider |
| Existing suite after supplementing the isolated environment | 600 passed, 0 failed, 8 hardware tests deselected, 4 warnings in 69.80 seconds |
| Additional regression cases | All 9 failed their expected-behavior assertions. The reproduction matrix below records each outcome. |
| Live GPU and Ollama inference, actual fine-tuning | Outside the test run. Hardware performance and model quality remain unverified. |

The existing [dashboard integration test](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/tests/integration/test_dashboard_full_flow.py#L17-L51) checks launch and mission ID retrieval. It stops before the terminal state, evidence and report can be checked. This helps explain how a passing suite can coexist with incorrect completion reports.

## Findings and recommended changes

### 1. Clean installations fail before the CLI starts

**P0 · Reproduced.** The [dependency manifest](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/pyproject.toml#L10-L24) and [lockfile](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/uv.lock) omit SQLAlchemy and HTTPX. The [memory models](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/memory/models.py#L12-L23) import SQLAlchemy at startup. The [Ollama provider](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/model/ollama.py#L1-L15) imports HTTPX. The development environment also lacks pytest and pytest-asyncio.

With the locked packages installed and `src` on the Python path, `python -m nova.cli.main status --provider mock` raised `ModuleNotFoundError: No module named 'sqlalchemy'`. The test run above used SQLAlchemy 2.1.10 with asyncio support, HTTPX 0.29.0, pytest 9.2.0 and pytest-asyncio 1.5.0 as temporary additions.

**Proposed dependency update**

```powershell
uv add "sqlalchemy[asyncio]>=2.0" httpx
uv add --dev pytest pytest-asyncio
```

Commit the updated manifest and lockfile together. In CI, start from a clean checkout and an empty virtual environment, then run the following checks.

```powershell
uv sync --locked
uv run --locked nova status --provider mock
uv run --locked pytest -m "not hardware"
```

### 2. Rollback can delete files that existed before the plan

**P0 · Reproduced.** [Snapshot capture](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/agent/snapshot_manager.py#L86-L146) applies prefix matching, so the `.git` exclusion also skips `.github`. [Comparison and rollback](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/agent/snapshot_manager.py#L154-L215) traverse the whole workspace using exact directory names. Files omitted from the baseline can therefore appear as newly created and be deleted. Capturing only `src` also leaves files elsewhere exposed to deletion. The [plan command](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/cli/plan_cmd.py#L98-L104) enables rollback on failure.

**Change.** Store the original scan roots and exclusion rules with each snapshot. Use one path enumerator for capture and comparison, matching complete path components. Record unreadable paths as unknown and preserve them. Delete a file only when the baseline establishes that it was absent within the monitored scope. Report any incomplete rollback.

**Acceptance check.** A no-op rollback preserves all pre-existing files byte for byte. A scoped rollback leaves everything outside the scope untouched. Files genuinely created within the scope are still removed.

### 3. Restore removes the live SQLite database before replacement

**P0 · Reproduced.** [The restore method](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/memory/backup.py#L82-L106) verifies a backup, copies it to a temporary file, unlinks the target and then renames the copy. A simulated rename failure left the original database missing from its normal path.

**Change.** Coordinate restore with active database connections. Stage and validate a unique temporary database in the target directory, then replace the destination in one operation, such as `os.replace`. Handle SQLite journal files and cleanup explicitly.

**Acceptance check.** Force the replacement to fail and verify the original database remains readable with its latest rows. On success, reopen the database and check integrity and restored contents.

### 4. Dashboard missions report success without successful execution

**P0 · Reproduced and traced in code.** [Launch](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/api/routes.py#L438-L469) schedules four fixed steps and lists a Markdown report path immediately. [The worker](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/api/routes.py#L375-L423) sleeps and asks the model to describe each tool's result. [Agent generation](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/agent/orchestrator.py#L42-L75) sends the prompt to the provider. This path never dispatches the named search, retrieval or verification tools. When the provider raises, the worker substitutes completion text. All four steps and the summary call failed in the test, yet the mission reported `COMPLETED`. A successful mock run also listed a report that did not exist.

**Change.** Execute the plan through the shared tool runner. Record actual tool outputs, source references and errors. Bound retries for transient failures. Fail the mission when a required step fails, and publish an artifact path only after the report is written and verified. Finalize success after the summary and all required outputs are ready.

**Acceptance check.** An offline provider produces `FAILED` with an actionable error. A successful research run produces inspectable sources and a readable report whose citations resolve to collected evidence.

### 5. Mission limits and cancellation do not control the worker

**P0 · Reproduced for step limits and cancellation.** The [request schema](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/api/schemas.py#L184-L190) exposes `max_steps`, `interactive` and `dry_run`. The [launch handler](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/api/routes.py#L438-L493) returned four steps when asked for one. Code inspection found no planning-only or per-step approval branch. The [stop handler](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/api/routes.py#L536-L565) changes the status without cancelling the task. The [worker](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/api/routes.py#L354-L410) only checks cancellation at the start of each step. A stop during the final call changed from `STOPPED` back to `COMPLETED`.

**Change.** Apply limits during planning, return a plan for dry runs and await approval before interactive actions. Track the task for each mission, cancel it on stop and guard terminal state transitions. Reject unsupported options explicitly until implemented.

**Acceptance check.** One requested step permits at most one step. Dry runs have no tool side effects. Interactive steps wait for approval. Stopping during any step or summary prevents further work and preserves the stopped state.

### 6. CLI missions assign 91% confidence without evidence

**P1 · Reproduced.** The [CLI](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/cli/main.py#L274-L288) constructs a [mission runner](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/orchestrator/mission.py#L107-L124) with an initially [empty tool registry](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/tools/registry.py#L69-L80). The runner [skips unavailable tools](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/orchestrator/mission.py#L216-L248), assigns 0.88 per step and [returns 0.91 for a completed mission](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/orchestrator/mission.py#L314-L326). A mock model answering “I don't know” produced zero sources and 91% confidence.

**Change.** Register the intended tools and surface missing required capabilities. Mark unsupported conclusions as unverified. Base any numeric score on source quality, independent corroboration, contradictions and verification outcomes. Calibrate it against labeled examples before presenting a percentage to users.

**Acceptance check.** An unsupported answer with no sources cannot earn a high confidence rating. A verified conclusion links to its evidence and explains how contradictory sources affect its rating.

### 7. The standalone API server silently selects a mock provider

**P1 · Reproduced.** [`nova serve`](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/cli/main.py#L962-L970) calls the [app factory](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/api/app.py#L47-L56) with no provider, selecting `MockProvider`. Intercepting Uvicorn startup confirmed the choice. The [dashboard command](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/cli/dashboard_cmd.py#L64-L78) already resolves a provider.

**Change.** Expose the same provider, model and Ollama URL options for both commands. Use the same resolver, make fallback visible and expose the active provider in status responses.

**Acceptance check.** Inject a selected provider into the resolver and confirm both entry points use it. Explicit Ollama selection should report an unavailable daemon clearly.

### 8. The dashboard presents sample data as live state

**P1 · Code inspection.** The [graph endpoints](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/api/routes.py#L166-L246) always return or search a fixed architecture diagram. [Telemetry and training routes](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/api/routes.py#L253-L327) use 48.5 °C whenever CUDA is available and return a predefined completed training run. CPU and RAM readings can come from psutil. A user cannot reliably infer what the system learned, whether training ran or how hot the GPU is.

**Change.** Query the active graph store for list, search and detail views. Read metrics from the selected run. Show an idle state when there is no run, and show unavailable measurements as unknown. Label demonstration data explicitly and keep it separate from live data.

**Acceptance check.** A newly stored entity appears in graph search and detail. An empty run history shows no completed run. Missing temperature sensors produce no invented value.

## Regression matrix

These nine additional cases ran separately from the repository suite. Each row describes a failing assertion on the reviewed commit and the intended behavior after repair. Use temporary directories, a disposable database and a stub provider. Intercept server startup to avoid starting a live service.

| # | Setup | Observed | Expected |
| --- | --- | --- | --- |
| 1 | Snapshot an unchanged workspace with `.github/workflows/test.yml`, then roll back | Workflow deleted | File unchanged |
| 2 | Snapshot only `src` with an existing root `notes.txt`, then roll back | Notes deleted | Notes unchanged |
| 3 | Back up SQLite, add a row and force the final replacement to fail | Live path missing | Original database and row survive |
| 4 | Stub provider resolution and inspect the app passed to Uvicorn by `serve` | Default mock selected | Resolved provider used |
| 5 | Run a CLI-style mission with an empty registry and an explicit non-answer | Zero sources, 0.91 confidence | Unverified, no positive evidence score |
| 6 | Launch with `max_steps=1` | Four steps | At most one |
| 7 | Make every generation call raise an offline error | Mission completed | Mission failed |
| 8 | Finish a mock mission in a clean directory and check every listed artifact | Missing Markdown file | Every listed file exists |
| 9 | Block the final step, stop the mission, then release the step | Stopped became completed | Stopped remains terminal |

## Architecture and learning capabilities

NOVA separates model providers, identity, memory, planning, verification and model lifecycle code. The mock provider makes deterministic tests feasible on a CPU. The documentation covers architecture, testing and user workflows, and the [README](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/README.md#L7-L14) identifies simulated trainers. Preserve these strengths while connecting the application entry points.

| Capability | Assessment at the reviewed revision |
| --- | --- |
| Local inference | Ollama integration exists. Live inference quality was not measured. |
| Knowledge and retrieval | SQLite memory, graph storage and web ingestion exist. The [chat context builder](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/agent/context.py#L26-L62) assembles identity, supplied history and input without retrieving persistent memories itself. Verify retrieval across all chat paths. |
| Agent execution | ReAct planning, a DAG runner, cognitive roles, an error journal and verification components exist. The standard CLI and dashboard mission paths do not consistently use them. |
| Training | [QLoRA](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/training/qlora.py) and [DPO](https://github.com/munna7862/Mymodel/blob/0d70ed6dad27f5982b7049551f65d6b17132c47a/src/nova/training/dpo_trainer.py) simulate training and produce manifests. The review found no demonstrated improvement in model weights. |
| Model lifecycle | Dataset curation, evaluation, promotion, rollback and canary components provide a basis for experiments. End-to-end autonomous improvement remains unverified. |

### Proposed execution flow

Use one orchestrator for CLI, dashboard and API requests. Share provider selection, retrieval, tool registration, execution state and verification. Record the origin of each observation so generated claims cannot silently become verified evidence.

```mermaid
flowchart TD
    CLI[CLI] --> O[Shared orchestrator]
    UI[Dashboard] --> API[REST and WebSocket API]
    API --> O
    O --> C[Build context]
    M[SQLite memory and knowledge graph] --> C
    C --> P[Plan research]
    P --> T[Tool registry and DAG runner]
    T --> W[Search and retrieval]
    T --> L[Workspace tools]
    W --> V[Verify evidence and check contradictions]
    L --> V
    V --> S[Synthesize through the selected provider]
    S --> R[Check citations and save report]
    R --> K[Store verified findings]
    K --> M
    R --> E[Evaluate results and log errors]
    E --> D[Curate training candidates]
    D --> B[Train and benchmark candidates]
    B --> G[Promotion and rollback checks]
    G --> A[Approved model]
    A --> S
```

### Proposed delivery sequence

P0 covers immediate recovery and reliability work. P1 connects services and improves evidence quality. P2 evaluates model changes after the earlier behavior is measurable. For the target RTX 3050 with 6 GB VRAM and 16 GB system RAM, prioritize retrieval and verification before budgeting for fine-tuning.

| Proposed sprint | Priority | Deliverable and exit criterion |
| --- | --- | --- |
| 28 | P0 | Declare dependencies and add clean-install CI. Mock startup and non-hardware tests pass from the lockfile. |
| 29 | P0 | Repair snapshot scope and SQLite replacement. Regression cases 1–3 pass. |
| 30 | P0 | Repair mission failure handling, limits, cancellation and artifacts. Cases 6–9 and dry-run and approval checks pass. |
| 31 | P1 | Share provider resolution and mission execution. Case 4 passes and identical inputs exercise the same services across interfaces. |
| 32 | P1 | Connect graph, training and telemetry views to measured state. Empty, unavailable and simulated data are distinct. |
| 33 | P1 | Verify claims and track citations and contradictions. Case 5 passes and unsupported claims are flagged. |
| 34 | P1 | Retrieve verified memories during chat. A new session recalls a saved fact with its original source. |
| 35 | P2 | Establish repeatable benchmarks for retrieval, factual accuracy, citation support, latency and memory use. Record the baseline. |
| 36 | P2 | Test real adapter training within measured memory and thermal limits. Identify the generated weights and compare against the baseline. |
| 37 | P2 | Validate promotion, canary monitoring and rollback with both improved and deliberately regressed candidates. |

**End-to-end milestone.** Run one research question through each interface. Retrieve relevant memory, gather missing evidence, flag conflicting claims, write a cited report and save verified findings. Restart the application and confirm recall with provenance. Repeat with an unavailable provider and confirm the system reports failure without publishing a successful result.

## Review scorecard

The overall assessment is an engineering judgment. The individual ratings summarize the review and do not measure model accuracy.

| Area | Rating | Main consideration |
| --- | --- | --- |
| Architecture | 8/10 | Clear subsystem boundaries |
| Code organization | 8/10 | Modular packages and typed schemas |
| Testing | 8/10 | Broad suite with gaps in outcome checks |
| Documentation | 8/10 | Extensive plans, guides and architecture notes |
| Memory | 7/10 | Substantial storage and retrieval components, uneven integration |
| AI reasoning and orchestration | 5/10 | Fixed execution paths and confidence values |
| Dashboard | 6/10 | Functional interface with sample data in live views |
| Installation and reproducibility | 4/10 | Missing dependencies |
| Data integrity | 4/10 | Confirmed rollback and restore defects |
| Production readiness | 4/10 | Recovery and mission correctness need attention |
