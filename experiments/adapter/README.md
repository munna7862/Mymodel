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
