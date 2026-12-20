# Sprint 39: controlled LoRA experiment

[Reviewed plan and handoff](https://github.com/munna7862/Mymodel/issues/46).
This sprint adds a runnable experiment, not a promoted model or a result about
generalization. Both validation branches use the same pinned 135M base, seed,
384 training prompts in a fixed shuffled family order, and 128 family steps.
Only depth differs (upper 12 vs all 30). A four-family memorization probe must
pass before the two configurations run. Selection ranks exact complete
validation families, then correct validation prompts, then smaller parameter
count and stable config name. The report records the applied rule and both
sets of inputs. A failed trial stops the run without publishing an adapter;
capture stderr if debugging a failed run.

A clean-base reload must reproduce the winner's full validation predictions.
Only `adapter_config.json` and `adapter_model.safetensors` are published in
`adapter/`; the run report is a sibling. The two-file digest uses the same
sorted relative-path and file-hash format as the registry. Held-out data is not
loaded or scored by the trainer. Sprint 38 split bytes and digests are unchanged.

## Offline tests (no weights/GPU)

```sh
python -m unittest discover -s tests/unit -p 'test_sprint3?_*.py' -v
```

The fixture backend exercises paired selection, shape and digest checks,
train/validation isolation, contextual token boundaries, and clean failure on
memorization/reload mismatches. It makes **no** claim to train the real base on
CPU. The registry cross-check requires the installed NOVA package and runs in
the complete hosted environment, not the source-only test directory.

## Optional future CUDA pilot

Use the existing isolated Windows CUDA environment and pinned local base files
from the adapter README, and close other GPU jobs before the run. No downloads
are performed by the runner. From the repository root:

```powershell
uv run --offline --locked --project experiments/adapter python -m experiments.adapter.train39 --cuda --output models/pilot-39
```

The runner aborts on the existing AC, temperature, free memory and cooperative
time checks. These guards cannot recover a hung driver. This command was not
run on the CPU-only cloud computer, so real loss, CUDA memory, and model quality
are unverified. No promotion or application training path is changed.
