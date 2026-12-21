# Project NOVA post-PR #58 handover and repository review

**Reviewed revision** [`29911af`](https://github.com/munna7862/Mymodel/commit/29911af1599d5dc6e72cc3076b6c1c0cf4a6bf8d) on `main`

**Overall assessment** Solid safety architecture from Sprints 38–51 · Concrete blockers remain before the real 3B GPU trial and 3B evaluation

The core safety controls merged through [PR #58](https://github.com/munna7862/Mymodel/pull/58) are in place, and `main` is synced to `29911af` with a clean tracked working tree. However, several blockers, defects in the unmerged draft branches, and handover gaps should be addressed before attempting the guarded Sprint 40 GPU trial or claiming 3B evaluation readiness.

**First priority** — Provision `bitsandbytes` in the Python 3.12 adapter environment, stage a flat Qwen2-3B safetensors snapshot with an external manifest, and add 4-bit NF4 / configurable-batch evaluation support before running P1 3B evaluations on the 6 GB RTX 3050.

## Evidence and scope

The review covered the Cloud Codex handover document, `main` at `29911af`, unmerged draft branches `origin/feature/sprint-48-profile-replay` (`ed6bf51`) and `origin/feature/sprint-50-doctor-check` (`89f1507`), and the local Windows workstation environment.

| Check | Result |
| --- | --- |
| Git state on `main` | `29911af` (`Merge pull request #58 from munna7862/bugfix/stabilize-recovery`), clean tracked tree |
| GPU telemetry (`nvidia-smi`) | `NVIDIA GeForce RTX 3050 6GB Laptop GPU`, driver `591.66`, `4,911 MiB` free VRAM of `6,144 MiB`, `40°C` |
| Root `.venv` Python | Python `3.11.16` (no `torch`; CI and `experiments/adapter` target Python `3.12`) |
| `experiments/adapter` environment | Locked manifest omits `bitsandbytes`; offline `uv run` could not install `torch==2.7.1+cu126` from cache |
| Non-hardware pytest suite (restricted Windows sandbox) | `1,100 passed`, `32 failed` (all `os.link()` `PermissionError: [WinError 5]`), `4 skipped`, `8 deselected` |
| Live CUDA trial & 3B evaluation | Not run; blocked by missing `bitsandbytes` and missing flat 3B safetensors snapshot + manifest |

## Findings and recommended changes

### 1. Critical blockers for P0 (Sprint 40 GPU trial) and P1 (3B evaluation)

#### 1.1 `bitsandbytes` is missing from the adapter environment lock

**P0 · Verified.** [`experiments/adapter/train40_cuda.py`](../../experiments/adapter/train40_cuda.py) imports `bitsandbytes` and immediately refuses with `manual_cuda_dependencies_unavailable` if absent. However, [`experiments/adapter/pyproject.toml`](../../experiments/adapter/pyproject.toml) and [`experiments/adapter/uv.lock`](../../experiments/adapter/uv.lock) lock `torch==2.7.1+cu126`, `transformers==4.57.6`, `peft==0.18.1`, `accelerate==1.16.0`, `psutil==7.2.2`, and `safetensors==0.8.0`, without `bitsandbytes`.

**Fix:** Add a Windows CUDA 12.6–compatible `bitsandbytes` dependency (for example, as an optional extra in `experiments/adapter/pyproject.toml`) or provision it explicitly into the Python 3.12 `experiments/adapter` virtual environment before running `train40 --run`.

#### 1.2 No local flat 3B Qwen2 safetensors snapshot or external manifest

**P0 · Verified.** [`experiments/adapter/train40.py`](../../experiments/adapter/train40.py) requires a flat directory of regular files (no symlinks, so standard Hugging Face Hub cache directories fail), a `Qwen2ForCausalLM` configuration inside the 2.5B–3.5B envelope, and an **external** manifest containing exact file sizes and SHA-256 digests.

Currently:
- `models/` only contains legacy simulated 228-byte stubs (`adapter_model.bin`) and an orphan `models/champion/active_champion.json` pointer.
- `~/.cache/huggingface/hub` only contains `models--Kreuzzelg--qwen36-35b-a3b-colibri-i4-gs64`.
- Ollama GGUF weights cannot be loaded by `train40.py`.

**Fix:** Download a flat safetensors snapshot of `Qwen/Qwen2.5-3B-Instruct` (or `cognitivecomputations/Dolphin3.0-Qwen2.5-3b`) at a pinned 40-character commit SHA and generate an external SHA-256/size manifest outside the snapshot directory.

#### 1.3 `evaluate.py` (and Sprint 48 `replay.py`) will OOM on a 6 GB RTX 3050 for 3B models

**P1 · Verified.** `torch_scorer` in [`experiments/adapter/evaluate.py`](../../experiments/adapter/evaluate.py) (also used by Sprint 48's `replay.py`) loads the base model in **unquantized `torch.float16`** on CUDA with **`batch=12`** hardcoded and no quantization or batch-size CLI flags.

- A ~3.09B Qwen2 model in FP16 requires roughly ~5,900 MiB for weights alone—before CUDA context, PEFT adapter tensors, and `batch=12` activations.
- Current free VRAM is `4,911 MiB` (of `6,144 MiB` total).
- Falling back to CPU loads `torch.float32` (~12.4 GB weights alone on 16 GB system RAM).

**Fix:** Before P1 3B evaluation, add configurable `--batch` and explicit, record-pinned 4-bit NF4 loading support to [`experiments/adapter/evaluate.py`](../../experiments/adapter/evaluate.py) and [`src/nova/evaluation/run_record.py`](../../src/nova/evaluation/run_record.py) so evaluation fits within 6 GB VRAM and `replay.py` reproduces the exact configuration.

#### 1.4 P1 evaluation scope exceeds what the frozen benchmark measures

**P1 · Verified.** The handover asks P1 to compare *"accuracy, factuality, latency, safety and regressions."* Today's frozen benchmark (`sprint38_evidence` in [`src/nova/evaluation/run_record.py`](../../src/nova/evaluation/run_record.py)) only scores constrained 3-way `A`/`B`/`N` source selection, family completeness, and total run duration. It does not evaluate open-ended factuality, per-prompt latency, or safety/prompt-injection defense listed in [`config/promotion.yaml`](../../config/promotion.yaml).

**Fix:** Split P1 into:
- **P1a:** 3B base profile registration plus frozen `sprint38_evidence` A/B/N comparison (base vs. adapter).
- **P1b:** Building and freezing open-ended factuality, per-prompt latency, and safety/prompt-injection benchmarks before any promotion decision.

#### 1.5 Token-limit inconsistency in `train40_cuda.py`

**P2 · Verified.** [`experiments/adapter/train40_cuda.py`](../../experiments/adapter/train40_cuda.py) sets `MAX_TOKENS = 512`, while `choices_in_context()` imported from [`experiments/adapter/train39.py`](../../experiments/adapter/train39.py) hardcodes `0 < len(prefix) <= 256`.

**Fix:** Align these limits (or pass an explicit `max_tokens` parameter) so they cannot diverge unexpectedly on a different tokenizer.

---

### 2. Bugs and gaps in existing draft branches

#### `origin/feature/sprint-50-doctor-check` (`89f1507`, `src/nova/doctor_check.py`)

1. **Misses orphan `active_champion.json` when the registry manifest is missing.** `_registry()` immediately returns `[INFO] no registry at ... yet` when `registry_manifest.json` does not exist, without checking whether `champion_dir/active_champion.json` exists. This contradicts PR #58's safe-recovery guarantees and already triggers on the local workspace, where `models/champion/active_champion.json` exists with no `models/registry/registry_manifest.json`.
2. **Read-only contract hazard and empty-registry edge case.** `_registry()` instantiates `ModelRegistry(...)` directly, which calls `mkdir(parents=True, exist_ok=True)` and invokes `get_active_champion()` (which raises `ChampionPointerError` when a valid empty manifest has `active_champion_version=None`). A strictly read-only doctor should parse and validate JSON directly without mutating constructors.
3. **Shallow ledger validation.** `_ledger()` only checks `entry.get("type") in {"claim", "training_start", "outcome"}`, not required keys (`at_utc`, `consent_id`) or valid ISO timestamps. A `claim` entry missing `at_utc` passes `doctor check` yet crashes `CycleLedger.claim()` later.
4. **Test coupling and missing governance artifacts.** Its test imports from `test_sprint_46_base_profiles`, and the branch lacks a `task.md` entry, QA/security review, and PR documentation.

#### `origin/feature/sprint-48-profile-replay` (`ed6bf51`, `experiments/adapter/replay.py`)

- Core profile lookup and pre-/post-scoring snapshot verification via `run_record.base_profile` and `evaluate.validate_snapshot` are clean.
- **Two caveats:**
  1. Inherits the 3B FP16 OOM issue through `evaluate.torch_scorer`.
  2. Adds further cross-module test imports (from `test_sprint_41_independent_evaluation` and `test_sprint_46_base_profiles`) and lacks `task.md` / QA / PR governance artifacts.

---

### 3. Design, portability, and repository hygiene findings

#### 3.1 Sprint 52 (`nova learning audit`) — consent history does not exist yet

- [`ConsentStore`](../../src/nova/scheduler/learning_gate.py) overwrites `config/learning_consent.json` in place on every `grant()` and `revoke()`. Only cycles that actually executed leave `consent_id` / `consent_version` records in `ledger.jsonl`.
- **Fix:** Either scope Sprint 52 to *current consent state + ledger-referenced consent IDs*, or add an append-only consent event log written on `grant()` / `revoke()`.
- Additionally, `CandidateAdapterRegistry._load_index()` in [`src/nova/training/adapter_registry.py`](../../src/nova/training/adapter_registry.py) silently swallows JSON errors and returns `{}`, and `load_candidate_adapter()` still expects simulated JSON `adapter_model.bin` instead of `adapter_model.safetensors`. Sprint 52 should read `candidate_registry.json` strictly so corruption is never hidden.

#### 3.2 Sprint 49 (test fixture consolidation)

Confirmed cross-module test imports on `main`:
- `tests/integration/test_sprint_47_dry_run.py` → `test_sprint_41_independent_evaluation`, `test_sprint_42_promotion_controls`, `test_training_scheduler`
- `tests/unit/test_sprint_41_independent_evaluation.py` → `test_sprint_42_promotion_controls`
- `tests/unit/test_sprint_43_opt_in_learning.py` → `test_training_scheduler`
- `tests/unit/test_sprint_45_replay.py` → `test_sprint_41_independent_evaluation`
- Plus draft branches Sprint 48 and Sprint 50.

**Recommendation:** Move shared helpers into [`tests/conftest.py`](../../tests/conftest.py) or `tests/helpers/` **before** finalizing Sprints 48 and 50 so those tests are not rewritten twice.

#### 3.3 Windows `os.link()` portability caveat

Both `write_record` in [`experiments/adapter/evaluate.py`](../../experiments/adapter/evaluate.py) and `import_evaluation` in [`src/nova/training/model_registry.py`](../../src/nova/training/model_registry.py) rely on `os.link()` for no-clobber writes. This succeeds on standard NTFS and Windows GitHub Actions, but raises `PermissionError: [WinError 5]` in restricted Windows sandboxes or non-NTFS volumes (32 tests hit this during the sandboxed run; the remaining 1,100 passed, 4 skipped, 8 hardware excluded). Consider a lock or `O_CREAT | O_EXCL` fallback if broader Windows portability is desired.

#### 3.4 Tracker, documentation, and workspace hygiene

- [`task.md`](../../task.md) still carries **Sprint 27** as its header, omits Sprints 38–47 entirely, and still lists PR #58 as open even though it is merged.
- [`README.md`](../../README.md) stops at Sprint 37 and omits `nova learning`, `nova doctor`, and Sprints 38–51.
- `planning/sprints/` has no plan files for Sprints 38, 39, 40, 45, or 47.
- Root `.venv` runs Python `3.11.16` while CI ([`.github/workflows/tests.yml`](../../.github/workflows/tests.yml)) and `experiments/adapter` target Python `3.12`.
- `origin/feature/sprint-22-web-qa-synthesis-and-qlora-training` remains unmerged on remote, and ~30 older local sprint branches remain.

---

## 4. Recommended execution order

1. **Consolidate master tracker and clean stale workspace state** — Update [`task.md`](../../task.md) and review/archive the orphan local `models/champion/active_champion.json`.
2. **Unblock P0 (Sprint 40)** — Provision the Python 3.12 `experiments/adapter` environment with `bitsandbytes`, download a flat Qwen2.5-3B safetensors snapshot + external manifest, align `MAX_TOKENS` / `choices_in_context`, verify `train40` preflight, then run the guarded 12-step QLoRA trial.
3. **Add 6 GB VRAM evaluation support for P1** — Add configurable `--batch` and explicit, record-pinned 4-bit NF4 loading to `evaluate.py` and `run_record.py` before proposing and benchmarking the 3B base profile (splitting P1a vs. P1b).
4. **Finalize remaining sprints in order** — Sprint 49 (shared test fixtures) → finalize Sprint 48 (profile replay) → fix bugs in and finalize Sprint 50 (`nova doctor check`) → design and implement Sprint 52 (`nova learning audit`), following [`.agents/AGENTS.md`](../../.agents/AGENTS.md) on separate feature branches.
