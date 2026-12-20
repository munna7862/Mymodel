# Offline LoRA pilot

This optional experiment trains a small adapter on synthetic source-selection questions. The application, its training commands and the champion registry never load it. The application dependency lock remains unchanged.

## Reproduce on a Windows x64 NVIDIA laptop

Use Python 3.12, uv, a CUDA 12.6 capable driver and `nvidia-smi`. Plug into AC, close other GPU jobs and reserve disk space for the 2.5 GiB PyTorch download, its extracted environment and the 269 MB base weights. Run these commands from the repository root. Setup uses the network. The training command works offline.

```powershell
uv sync --locked --project experiments/adapter --python 3.12
$folder = "models/pilot-smol"
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$revision = "12fd25f77366fa6b3b4b768ec3050bf629380bac"
foreach ($file in "config.json","tokenizer.json","tokenizer_config.json","model.safetensors") {
    curl.exe --fail --location --continue-at - --output "$folder/$file" "https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/resolve/$revision/$file"
    if ($LASTEXITCODE -ne 0) { throw "Download failed for $file" }
}
uv run --offline --locked --project experiments/adapter python experiments/adapter/pilot.py
```

The script checks four file digests and uses local safetensors for [SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac). It refuses existing `models/pilot-36` output. Preserve or relocate a previous run before repeating. A successful run publishes the adapter, its configuration and `report.json` together. Compare the SHA-256 in the report with `Get-FileHash models/pilot-36/adapter_model.safetensors`. Do not copy these weights into the 3B model.

## Verify saved weights

Run `uv run --offline --locked --project experiments/adapter python experiments/adapter/verify_weights.py` to check the local report, dimensions and all 12 effective weight updates on CPU. Add `--report reports/sprint_36_adapter.json` to check the exact original artifacts against the [recorded trial](../../reports/sprint_36_adapter.json). A new training run can produce different file hashes.

## Experiment design

- A fixed seed generates 48 training and 18 held-out questions. The numeric port identifiers are disjoint. Each question has two snippets and a single correct choice among A, B or N (neither). Each class has six held-out examples.
- The baseline and candidate rank the same three single-token completions. The task measures whether a source explicitly mentions the queried port. It does not test open-ended factual accuracy, retrieval, citation generation or adversarial evidence.
- Train one pass, batch size one, at most 96 prompt tokens. AdamW updates rank-four LoRA matrices on the query and value projections of the last six layers. The base stays frozen. The training loss uses the full vocabulary. The script checks the updated tensors, reloads the adapter on a fresh base and compares all held-out predictions to the in-memory candidate.
- Accuracy covers all 18 questions. Source accuracy covers 12 answerable questions and abstention recall covers six unanswered ones. Gains and regressions count paired changes in correctness. Median latency includes tokenization, forward pass and synchronized selection after warmup. GPU allocation peaks are measured separately for each evaluation. Overall reserved memory includes training and reload. Results may vary across hardware and software versions.

## Limits

Only one pilot can hold the local SQLite lock. The process selects GPU 0 by UUID and caps the PyTorch caching allocator at half of device capacity. Checks require AC power, at least 4096 MiB available RAM, 1536 MiB free VRAM and a GPU temperature below 78 °C. The 300-second deadline and telemetry checks are cooperative between operations. A hung driver can exceed this deadline. Sampled extrema may miss brief peaks. This foreground experiment does not start an idle worker or coordinate with unrelated GPU jobs.

## Sprint 37 learning diagnostics

Use the same pinned base and isolated environment described above. A clean checkout can run the new experiment without the locally retained Sprint 36 adapter.

```powershell
uv run --offline --locked --project experiments/adapter python -m experiments.adapter.learn --without-replay
uv run --offline --locked --project experiments/adapter python -m experiments.adapter.verify_learning
```

Omit `--without-replay` on the original machine to reproduce the Sprint 36 decisions using both artifact checksums. The recorded run included this replay. Skipping it leaves the replay field null and still trains from the same frozen base. The CPU verifier reads `models/pilot-37` and checks both adapters. A new run refuses to overwrite this directory.

The same power, temperature, allocator and memory limits apply throughout this foreground experiment. Its cooperative deadline is ten minutes across the memorization check, both training runs and evaluation. Each forward pass checks telemetry. A failed trial discards staged weights. It never publishes an adapter to the application. Allow other memory-intensive jobs to finish first.

Each synthetic family has three subjects, two sources, three questions and both orders per question. Split by family before training. The three answer tokens must round-trip in context. The optimization objective is cross-entropy restricted to A, B and N, which matches the constrained evaluation. This gives no evidence of improved free-form generation.

The small run cycles through three training families, checking every 12 steps up to 120 steps. The two main runs each start from the same base. Both train rank-eight LoRA adapters with alpha 16 on query and value projections, one family per batch and one pass of AdamW at 0.0005. Only the number of adapted layers changes. Validation accuracy determines the winner, then both-orders accuracy, then the first configuration. Reload must reproduce validation decisions before the base and winner see the final 84 families.

Order consistency checks whether swapping the sources swaps A and B or preserves N. Always predicting N would be perfectly consistent. Read this alongside the fraction of questions answered correctly in both orders. Decisions in a family are related, so the 504 prompts do not constitute 504 independent observations.

The Windows worker releases its own idle memory between model loads. The completed experiment used lazy CUDA module loading and two OpenMP threads. For the separate post-selection probes, run `uv run --offline --locked --project experiments/adapter python -m experiments.adapter.learn --transfer`. This requires the exact recorded upper-layer weights and configuration. It verifies their checksums before inference and writes to `models/transfer-37`. This command never trains. Without the original local weights, the ordinary offline suite can still recompute [all reported scores](../../docs/testing/qa_review_sprint_37.md) from the committed predictions.
