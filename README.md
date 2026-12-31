# Project NOVA

A local, offline-first research agent built around a small open model (`Dolphin3.0-Qwen2.5-3b`) served by Ollama. NOVA wraps the model with persistent identity, layered memory, verification, a multi-step tool planner, a web research pipeline, a training-data and model-promotion pipeline, and a web dashboard. It targets one laptop (RTX 3050, 6 GB VRAM, 16 GB RAM) with no paid APIs and no cloud GPUs.

Python package: `nova` **2.0.0**.

## Status

Project NOVA has completed Sprints 00–53 across local research, memory, safety controls, verified offline evaluation, and guarded 3B QLoRA experimentation. See [`task.md`](task.md) for the consolidated master tracker and merged PR links.

- **Real**: inference through Ollama, SQLite memory, the knowledge graph, web ingestion and search, the ReAct tool planner, the FastAPI/WebSocket server, the dashboard, opt-in learning consent with append-only history and read-only audit (`nova learning status|enable|disable|audit`, PRs #51, #67), safe lock recovery and read-only health checks (`nova doctor check|locks|repair-pointer`, PRs #54, #58, #66), and independent evaluation record verification and replay (`src/nova/evaluation/run_record.py`, `experiments/adapter/evaluate.py`, `nf4.py`, `replay.py`, PRs #49, #56, #57, #61, #62, #65).
- **Experimental (isolated & inactive)**: guarded local QLoRA experiments under [`experiments/adapter/`](experiments/adapter/README.md) — `train40` (offline snapshot preflight + 12-step Qwen2.5-3B smoke trial, PRs #52, #60), pinned `qwen2.5-3b` profile and NF4 double-FP16 evaluation for 6 GB RTX 3050 GPUs (PRs #61, #62), and `train53` balanced paired-family QLoRA training with full 384-row validation selection and per-slice regression gates (PR #63; CPU-verified, live RTX 3050 sweep pending). These adapters stay isolated and inactive and are never auto-promoted.
- **Simulated**: the production scheduler trainers (`src/nova/training/qlora.py`, `dpo_trainer.py`) still generate synthetic loss curves and write adapter manifests. They do not yet run GPU fine-tuning with Transformers/PEFT, and those libraries are not root package dependencies.

The [engineering review](docs/reviews/nova-review-0d70ed6.md) contains the original reliability roadmap.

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
uv sync --locked
ollama pull nchapman/dolphin3.0-qwen2.5:3b

uv run nova status
uv run nova chat
uv run nova dashboard            # http://127.0.0.1:8000, opens the browser
uv run nova serve                # API only; Swagger at /docs, WebSockets at /api/v1/ws/chat and /api/v1/ws/telemetry
```

Most commands take `--provider ollama|mock|auto`. Use `--provider mock` to run without Ollama. Both `serve` and `dashboard` accept `--model` and `--ollama-url`. Check `GET /api/v1/status` for the active provider and model. Select `--provider ollama` to require a reachable daemon. NOVA passes the exact model tag to Ollama. Choose an installed tag instead of relying on a similarly named model.

## Verified research in chat

After a research mission saves a verified finding, ask about the topic in a new session. For example, if you researched Saturn, try the same question with and without recall.

```sh
uv run nova chat --provider ollama --prompt "What are Saturn's rings made of?"
uv run nova chat --provider ollama --no-recall --prompt "What are Saturn's rings made of?"
```

In **Agent Chat**, clear **Use verified research** to skip lookup for subsequent turns. The CLI and dashboard display the claims supplied to the model separately from its answer. Each label such as `[M1]` identifies a claim, source URLs without queries or fragments, and the dates NOVA fetched them. The model can still make mistakes or omit a citation.

- Recall uses local SQLite records with verified evidence. It works with a loopback Ollama server or the mock provider. The API restricts recall to local clients and checks the origin for browser requests. Keep the server on loopback.
- Recall checks source integrity and withholds expired, changed, unsafe or conflicting evidence. The age limit is 365 days, or 30 days for questions with words such as *latest* or *current*. Age starts at fetch time. To refresh a finding, run a mission with `--refresh`. Chat never searches the web to update a claim.
- Lookup uses up to eight topic terms and can use the last user question for short follow-ups. More than 128 candidate matches trigger a review message. At most four claims fit within 2,000 characters of added prompt context.
- The CLI no longer loads arbitrary recent database entries into each prompt. Recent conversation history still provides context. Disabling recall skips verified research lookup without deleting history or changing chat storage.

For JSON and SSE at `POST /api/v1/chat` and chat frames at `/api/v1/ws/chat`, send `"use_memory": false` to opt out. Inspect `recall` in the JSON response or final SSE completion object, or `metadata.recall` in the WebSocket `done` frame. A report contains `items`, `refresh_reasons` and a status of `matched`, `review`, `empty`, `disabled` or `unavailable`. A `review` report can still include independent claims that passed all checks.

### How concept matching works

If a verified mission saved *Jupiter has several natural satellites*, asking *Jupiter moons* can now retrieve that finding. The CLI and dashboard label it **Concept match**. The API reports `match_type` as `literal` or `concept` on each item. The stored sentence and evidence remain unchanged.

NOVA uses a [local English vocabulary](src/nova/memory/concepts.py) for synonyms, multiword expressions and selected categories. A question about fuel can match gasoline. A question specifically about gasoline requires more than the word *fuel*. An uppercase abbreviation such as *VLT* can match *Very Large Telescope* when another topic word such as *stars* also matches. Ambiguous abbreviations can still be wrong.

All retained topic terms must match. NOVA ranks more literal matches first and uses source freshness to break ties. Long questions with extra qualifiers or wording outside the vocabulary may miss relevant findings. Try a shorter topic or run a new research mission. The matcher runs locally without downloading an embedding model or building a second index.

## Mission behavior and recovery

- `nova mission` and the dashboard retrieve up to three matching excerpts from the 500 most recent completed chunks in `data/memory/nova_memory.db`. Use `nova web ingest` to populate the index. The claim review lists unsupported statements separately from the verified answer. Without matches, no conclusion is verified.
- `POST /api/v1/missions` accepts `max_steps` and `dry_run`. Preview requests return `PLANNED` without starting execution. The API rejects `interactive` with HTTP 422. Use `nova plan --interactive` for an interactive tool plan. Synthesis follows the requested steps. Offline conflicts can trigger one revised answer. Online missions may revise after each of two bounded retrieval rounds. Wait through `FINALIZING` for the memory result.
- Each app instance keeps its own mission status and live event history in memory. Mock-provider reports are labeled as simulations. A completed dashboard mission lists its saved Markdown report in `data/missions`. The report includes retrieved source URLs. Review those sources before relying on a draft.
- The dashboard graph uses the default memory database. The training chart reads the newest saved simulation under `models/candidates` or `models/dpo_adapter`. Missing measurements appear as unavailable.
- Use `nova backup create` with an existing SQLite database. Each successful run creates a distinct, integrity-checked snapshot. Stop all database users before restoring a backup. Restore refuses pending SQLite journal files. Reopen and close SQLite cleanly to handle recovery or checkpointing. Keep an independent backup and never manually discard journals.
- Run `nova plan --workspace-dir <directory>` with an existing directory. The file tools, shell working directory, audit log and rollback snapshot all use that directory. Workspace snapshots require a readable baseline and reject redirected paths. Avoid concurrent edits while a rollback-enabled plan is running.

### Refresh a verified finding

In chat, **Prepare refresh mission** copies the question into the mission form when evidence needs review. Check the goal, especially for short follow-ups, and launch the mission yourself. The web checkbox starts unchecked. You can also select **Refresh previously verified research** in the mission form.

```sh
uv run nova mission "Atlas stations" --provider ollama --refresh
uv run nova memory history --limit 10
```

The example assumes a prior verified finding and newer documents in the local index. To investigate online, add `--online`. This sends goal-derived searches to the selected provider, skips cached answers and seeks counterevidence within the existing limits. Check the goal for private details first. Chat never starts a search on its own.

Local API clients can send `{"goal":"Atlas stations","refresh":true}` to `POST /api/v1/missions`. Set `online` separately for authorized web access. Inspect `changes` on the completed mission. Refresh requires a local provider and local client. Browser requests must come from the same origin. Refresh events stay out of the shared live feed.

| Outcome | What happens |
| --- | --- |
| Reconfirmed | The same claim has newer evidence. A linked version replaces the prior one. |
| Corrected | A directly conflicting claim has newer support. All opposing sources must have expired, or each prior opposing URL must have revised content. |
| Disputed | Independent sources still disagree. NOVA withholds both versions until a later verified refresh resolves the conflict. |
| Skipped | The claim could not be safely linked or updated. Check the evidence, age, local document hashes and verification report. |

Only fully verified refresh reports with no recorded conflicts can update memory. New evidence must be at most 30 days old and strictly newer than every matched source. Expiration of prior evidence uses 365 days. These ages refer to fetch dates. A changed local index entry can block an update even after a web search. Review and ingest the current documents before retrying.

Refresh uses conservative English rules for negation, selected single-valued relationships and simple counts such as *Atlas has 12 stations*. Reworded findings or historical measurements may not qualify. Use ordinary missions for new topics. A refresh checks at most 16 findings against 10,000 stored research records with at most 128 related records. It skips ambiguous or oversized batches. Local history shows each saved decision, reason, mission, source and prior version. Skipped attempts do not create revisions.

### Schedule knowledge maintenance

From the project root, preview the queue without starting a model or changing memory. Then start the worker in its own terminal if you want periodic checks.

```sh
uv run nova maintenance plan
uv run nova maintenance watch
```

The worker checks immediately, then waits between cycles. Keep the terminal open and stop with Ctrl+C. Starting NOVA, the dashboard or the API alone does not enable maintenance. Use `uv run nova maintenance run` for one governed cycle. A manually started cycle may defer because typing counts as activity. Use `--model` to select a locally installed Ollama tag and `--config` for a different scheduler YAML file.

NOVA groups eligible verified claims by their original mission question. It prioritizes disputes, changed sources, expired evidence, authorized gaps and aging evidence in that order. Importance and age break ties. The planner checks up to 10,000 records. It skips invalid evidence and simulations. Preview includes the original questions, so treat its output as private. A due topic may still be cooling down.

| Setting in [config/scheduler.yaml](config/scheduler.yaml) | Default |
| --- | --- |
| `interval_minutes` | 60 minutes after each cycle |
| `age_days` | 30 days since the oldest supporting fetch |
| `cooldown_hours` | 24 hours per normalized goal |
| `cycle_limit` | 2 attempts per cycle, one at a time |
| `daily_limit` | 6 attempts per rolling 24 hours |
| `online_daily_limit` | 2 online attempts per rolling 24 hours, included in the total. Set to 0 to disable them. |
| `query_limit` | 2 searches per online attempt |
| `page_limit` | 4 page visits per online attempt |
| `max_steps` | 2 research steps plus synthesis |
| `timeout_seconds` | 120 seconds per research attempt, excluding atomic persistence |

The worker uses the existing idle, power, CPU, memory and available GPU checks before generation and polls while it runs. The default idle threshold is 20 minutes. The current idle probe supports Windows and defers if it cannot confirm inactivity. User activity or resource pressure interrupts generation. Failed and interrupted attempts consume budget. Keep the scheduler databases under `data/memory` to preserve cooldowns and budgets across restarts.

By default, scheduled research uses the local index and Ollama on loopback. Use a trusted local daemon and model. The worker refuses explicitly cloud-tagged models and never starts training. Only groups containing a selected record can be revised.

#### Find and authorize public questions

```sh
uv run nova maintenance gaps
uv run nova maintenance plan --research "How many moons does Mars have?"
uv run nova maintenance watch --research "How many moons does Mars have?" --search-provider duckduckgo
```

`gaps` groups the last 200 recorded local CLI recall misses and rechecks up to 20 frequent questions. It looks for single-line questions ending in `?` with recall enabled. Keep suggestions and previews private. Neither command sends questions online. In dashboard chat, **Prepare research mission** copies a question into an editable private mission with web access off. It does not run the mission or grant the worker permission.

Use `--research` with `run` or `watch` only for public text. Command arguments can appear in shell history and process listings. Repeat the option for up to 20 questions per invocation. Each needs one to eight searchable topic terms and 3–350 printable characters. An approved missing question or matching due topic can be sent to DuckDuckGo, Crossref or SearXNG with normalized spacing and a follow-up suffix such as “conflicting evidence”. Other scheduled topics stay offline. Restarting without the flags removes that permission.

The worker needs a second search before saving an online result. A low query or page cap can leave too little room for this check. Failed or timed-out requests prevent publication. New findings require exact support from independent sources, a verified report, topic overlap and no detected disagreement. These checks can miss paraphrases or accept related facts that only partly answer a question. Inspect the evidence before relying on a finding.

Read the last cycle and 20 recent attempts with `uv run nova maintenance status`, or open **Missions → Knowledge maintenance** and select **Update report**. The local read-only endpoint `GET /api/v1/maintenance` omits questions and evidence. Cycle completion means the worker finished checking the queue. Inspect each attempt for failure, interruption or changes. Use `uv run nova memory history` for actual prior and revised findings, linked by mission ID.

### Opt-in live research

The default mission checks local documents only. For a single web-enabled mission with a running Ollama model, use one of these commands.

```sh
uv run nova mission "Describe Saturn's rings" --provider ollama --online
uv run nova mission "Saturn rings" --provider ollama --online --search-provider crossref
uv run nova dashboard --provider ollama --enable-web-research --search-provider searxng
```

Choose one provider per invocation. DuckDuckGo is the default. For SearXNG, configure a trusted JSON-enabled instance through `NOVA_SEARXNG_URL` on the server or CLI host (default `http://localhost:8080`). [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) is an explicit option for scholarly works. NOVA uses its primary publisher links to locate pages. Search snippets and catalogue metadata never count as evidence. Rate limits, bot challenges and inaccessible pages can leave a mission unverified. A failed search does not switch providers or substitute simulated results.

For the dashboard or API, start `serve`, `dashboard` or `ui` with `--enable-web-research` and a real model. Keep this unauthenticated server on a trusted local interface. Check **Allow web research for this mission** or send `{"goal":"Saturn rings","online":true}` to `POST /api/v1/missions`. The checkbox resets after each launch. Preview and offline missions send no search queries. Web research is unavailable with mock generation. Only one online mission can run at a time per server process.

**Privacy.** The selected service receives search terms derived from the goal, including any private details you type there. Keep sensitive data out of online goals. NOVA never appends model output, local documents or working notes to outgoing queries. Read the `web` field of the mission detail endpoint for queries, visited URLs and verification checks. These also appear in the dashboard and saved report.

Outside explicit online refresh, NOVA uses local evidence first, then searches for missing or disputed support. It can split compound goals into two queries and issue one follow-up. A mission attempts at most three queries and six pages, with up to two redirects per page. Each page must use public HTTPS. Robots checks and address validation apply at each hop. Responses are capped at 512 KiB each and compressed responses are rejected. The web phase has a shared 45-second budget, with 240 seconds of model generation time across an online mission. Sources are processed sequentially. Only sanitized excerpts enter the prompt. Online pages stay out of the shared document index. Verified conclusions retain supporting quotes and URLs.

### How to read mission evidence

A verified conclusion needs matching complete sentences cited with numeric references such as `[1] [2]`. Each cited source must match. Two independent sources must pass the checks. NOVA groups common publisher domains, document hashes and normalized excerpt hashes. Eligible web or arXiv records need a document identity, an ingestion risk score below 0.5, and an ingestion date within 365 days. Age measures time since local ingestion. It cannot establish publication date or publisher reliability.

Coverage is the fraction of final statements verified. If one of two passes, the score is 50%. This measures support in the retrieved passages. It cannot estimate the probability that a statement is true. English sentence matching can miss paraphrases, compound claims, shared ownership and subtle disagreements. Review the quoted evidence. A conflict with an uncited passage also blocks promotion. The report preserves earlier conflicts after revision.

Only verified conclusions enter semantic memory with evidence and mission provenance. Mock output remains simulated. `scripts/curate_dataset.py` rechecks stored research for freshness, provenance, privacy and exact support at export time. Running a mission never starts training.

## CLI

| Command | Purpose |
| --- | --- |
| `nova status` | System status and telemetry |
| `nova chat` | Interactive terminal session with optional `--no-recall` |
| `nova mission "<topic>"` | Local-first research with per-claim verification. Add `--online` to allow web lookup |
| `nova serve` / `nova dashboard` (`nova ui`) | API server / web dashboard |
| `nova backup create\|list\|restore` | SQLite memory backups |
| `nova web ingest\|list\|search\|train` | Web ingestion, search and Q&A dataset synthesis |
| `nova memory graph\|reconcile\|export` | Knowledge graph queries, belief reconciliation, JSON/GraphML export |
| `nova training dpo` | Preference-pair mining and DPO run |
| `nova model hot-reload\|canary` | Adapter hot reload and canary rollback |
| `nova learning status\|enable\|disable\|audit` | Opt-in learning consent, append-only history, and read-only audit of attempts, lineage, evidence, and 24h limits |
| `nova doctor check\|locks\|repair-pointer` | Read-only system health report, safe stale-lock inspection/cleanup, and champion pointer repair |

Training scripts: `scripts/curate_dataset.py`, `scripts/train.py` (or `scripts/train.ps1`), `scripts/export_model.py`, `scripts/benchmark_inference.py`, `scripts/verify_env.py`. Guarded offline adapter experiments: `experiments/adapter/train40.py` (offline snapshot preflight; add `--run --output ...` for the 12-step smoke check), `experiments/adapter/train53.py` (balanced paired-family QLoRA runner, `plan`/`compare`/`run`), `experiments/adapter/evaluate.py` (`--base-profile qwen2.5-3b --nf4`), and `experiments/adapter/replay.py` (`--snapshot`/`--nf4`).

## Tests

```powershell
uv run pytest                          # unit and integration tests
uv run pytest -m "not hardware"        # skip tests that need the GPU and a running Ollama
```

Markers: `hardware` (live GPU and Ollama), `integration` (local daemon or network). The Windows CI workflow uses Python 3.12, checks locked installation and mock startup, then runs the non-hardware suite.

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

## License

[MIT](LICENSE)
