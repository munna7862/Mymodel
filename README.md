# Project NOVA

A local, offline-first research agent built around a small open model (`Dolphin3.0-Qwen2.5-3b`) served by Ollama. NOVA wraps the model with persistent identity, layered memory, verification, a multi-step tool planner, a web research pipeline, a training-data and model-promotion pipeline, and a web dashboard. It targets one laptop (RTX 3050, 6 GB VRAM, 16 GB RAM) with no paid APIs and no cloud GPUs.

Python package: `nova` **2.0.0**. Private repository.

## Status

Phases 0-19 are implemented (27 sprints). The latest work is the Phase 19 web dashboard and fixes to chat streaming and mission execution.

Be aware of what is real and what is simulated today:

- **Real**: inference through Ollama, SQLite memory, the knowledge graph, web ingestion and search, the ReAct tool planner, the FastAPI/WebSocket server and the dashboard.
- **Simulated**: the QLoRA and DPO trainers (`src/nova/training/qlora.py`, `dpo_trainer.py`) generate synthetic loss curves and write adapter manifests. They do not yet run GPU fine-tuning with Transformers/PEFT, and those libraries are not dependencies.

## What it does

- **Agent core and identity**: persistent identity and a REST + WebSocket API.
- **Memory**: episodic, semantic, procedural, social and working memory in SQLite, with backups, an entity-relation knowledge graph and belief reconciliation.
- **Learning loop**: verification, an error journal, autonomous thought and "dream" simulation passes, and sequential researcher/critic/simulator/verifier roles.
- **Research**: web and arXiv ingestion (scrape, sanitise, chunk, index), multi-engine search with recursive citation crawling and an SSRF guard.
- **Tools**: a ReAct multi-step planner that runs an execution DAG with loop circuit breakers and snapshot rollback; sandboxed tools under `config/tools_policy.yaml`.
- **Model lifecycle**: dataset curation, candidate training (simulated, see above), evaluation, promotion and rollback, Ollama hot reload and canary monitoring.
- **Dashboard**: single-page web UI with a live cognitive stream, knowledge graph view, hardware telemetry, training charts and mission controls.

## Tech stack

- Python 3.11+, managed with `uv`
- FastAPI, Uvicorn, WebSockets, Pydantic 2
- SQLite via `aiosqlite`, NetworkX
- Ollama (default model `nchapman/dolphin3.0-qwen2.5:3b` on `http://127.0.0.1:11434`)
- Vanilla JS + CSS dashboard served by the API
- pytest

## Quick start

```powershell
uv sync
ollama pull nchapman/dolphin3.0-qwen2.5:3b

uv run nova status
uv run nova chat
uv run nova dashboard            # http://127.0.0.1:8000, opens the browser
uv run nova serve                # API only; Swagger at /docs, WebSockets at /api/v1/ws/chat and /api/v1/ws/telemetry
```

Most commands take `--provider ollama|mock|auto`. Use `--provider mock` to run without Ollama.

## CLI

| Command | Purpose |
| --- | --- |
| `nova status` | System status and telemetry |
| `nova chat` | Interactive terminal session |
| `nova mission "<topic>"` | Autonomous research mission |
| `nova serve` / `nova dashboard` (`nova ui`) | API server / web dashboard |
| `nova backup create\|list\|restore` | SQLite memory backups |
| `nova web ingest\|list\|search\|train` | Web ingestion, search and Q&A dataset synthesis |
| `nova memory graph\|reconcile\|export` | Knowledge graph queries, belief reconciliation, JSON/GraphML export |
| `nova training dpo` | Preference-pair mining and DPO run |
| `nova model hot-reload\|canary` | Adapter hot reload and canary rollback |

Training scripts: `scripts/curate_dataset.py`, `scripts/train.py` (or `scripts/train.ps1`), `scripts/export_model.py`, `scripts/benchmark_inference.py`, `scripts/verify_env.py`.

## Tests

```powershell
uv run pytest                          # unit and integration tests
uv run pytest -m "not hardware"        # skip tests that need the GPU and a running Ollama
```

Markers: `hardware` (live GPU and Ollama), `integration` (local daemon or network). There is no CI workflow; tests run locally.

## Project structure

```
src/nova/
  agent/, agents/        agent core, ReAct planner, cognitive roles
  memory/, identity/     memory layers, knowledge graph, identity
  learning/, metacognition/, dreams/   verification, error journal, thought and dream loops
  search/, scraping/     web search, crawler, ingestion
  training/, evaluation/ dataset curation, trainers, evaluation, promotion, hot reload
  model/                 Ollama and mock providers
  orchestrator/, scheduler/   mission orchestration, idle scheduling, resource limits
  tools/, embodiment/    sandboxed tools
  api/, ui/web/, cli/    FastAPI app, dashboard, CLI
config/                  YAML for identity, scheduler, evaluation, promotion, tool policy
scripts/                 training, export and benchmark scripts
tests/                   unit, integration and Phase 0 hardware tests
docs/                    architecture, API, security, testing, and HTML user guides
planning/                master plan, phase plans, sprint files
```

User guides: `docs/overview.html`, `docs/gui_user_guide.html`, `docs/self_learning_guide.html`, `docs/training_guide.html`.
