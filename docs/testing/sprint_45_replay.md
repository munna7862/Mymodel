# Sprint 45 · Replay a local evaluation

Use the repository root and an already provisioned Python 3.12 environment that can import both NOVA and the adapter experiment dependencies. The standalone adapter environment alone does not include NOVA. For separate existing Windows environments, use a fresh PowerShell session with the project and adapter environments at their default locations.

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD\.venv\Lib\site-packages"
$python = ".\experiments\adapter\.venv\Scripts\python.exe"
& $python -B -m experiments.adapter.replay runs/eval-ood-base.json --dataset data/evidence
& $python -B -m experiments.adapter.replay runs/eval-ood-adapter.json --dataset data/evidence --adapter models/pilot-37/upper
# Approved base profile / guarded NF4 record (Sprint 48):
& $python -B -m experiments.adapter.replay runs/qwen-nf4-ood.json --dataset data/evidence --snapshot models/qwen2.5-3b --nf4
& $python -B -m experiments.adapter.replay runs/qwen-nf4-adapter-ood.json --dataset data/evidence --snapshot models/qwen2.5-3b --adapter runs/adapter --nf4
```

Choose the example matching the original record. Supply the canonical Sprint 41 JSON and the existing Sprint 38 export directory containing the named frozen split. The four pinned SmolLM2-135M files must already be in `models/pilot-smol`. A base-only record forbids an adapter. An adapter record requires the original directory with only `adapter_config.json` and `adapter_model.safetensors`. Use trusted, unchanged local files. Digest checks cannot protect against a concurrent writer that swaps files back.

Replay uses the harness on the current device, including its in-context A/B/N token checks and earliest-choice tie rule. Read the JSON on stdout and check `$LASTEXITCODE`.

| Exit | Meaning |
| --- | --- |
| 0 | Every row ID reproduced its recorded choice. |
| 1 | Inspect each mismatch ID, recorded and replayed choices and the gap between the two highest replay logits. A zero margin means a top tie. Small margins can be sensitive to precision but still count as mismatches. |
| 2 | Replay refused. Check the record, frozen split, base, token order, adapter identity and installed dependencies. |

**Sprint 48, approved base profiles and NF4 records.** A record that names an approved base profile (Sprint 46) needs `--snapshot DIR` with exactly that profile's pinned files; replay checks them before scoring and again before reporting, and refuses if they differ or changed. A legacy 135M record refuses `--snapshot` and `--nf4`. An NF4 record (`runtime.quantization == "nf4_double_fp16"`) requires `--nf4`, checks that the local `experiments/adapter/nf4.py` SHA-256 matches `runtime.nf4_source_sha256` before initializing CUDA, loads via `experiments.adapter.nf4.load` (never falling back to unquantized `torch_scorer`), confirms the returned `quantization` and `nf4_source_sha256` match, runs the final hardware guard before reporting, and maps `nf4.Refused` to exit code `2`. A non-NF4 record refuses `--nf4`. The JSON result includes `base_profile` and `quantization`. Note: NF4 replay does not take `pilot-lock.db` (staying strictly read-only), `nf4.load` sets offline `HF_*`/`CUDA_VISIBLE_DEVICES` environment variables for the process, and its disk check reads free space on the record's parent directory.

Replay does not publish a record, write the registry or authorize activation. Matching choices cannot authenticate the original run or establish model quality. CPU fixture tests replace the loader and scorer. Hardware reproducibility is unverified.

Run the offline fixtures in the provisioned project environment with `uv run --offline --locked pytest -q tests/unit/test_sprint_45_replay.py tests/unit/test_sprint_48_profile_replay.py`.
