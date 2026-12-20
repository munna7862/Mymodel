# Sprint 40: guarded local 3B QLoRA trial

The default command verifies a local Qwen2 snapshot against an independently supplied manifest. It does not import Torch, contact a model provider, load weights, or claim that CUDA is usable. Use a flat snapshot of regular files (not a Hugging Face cache directory of symlinks). Use a trusted model ID and full 40-character revision. The manifest must live outside the snapshot and take this shape:

```json
{"model_id":"Qwen/Qwen2.5-3B-Instruct","revision":"<full revision>","files":{"config.json":{"size":123,"sha256":"<64 hex digits>"}}}
```

List every file. For weights use either a single `model.safetensors` or numbered safetensors shards with their index; hashes establish identity relative to your trusted manifest, not provenance by themselves. No Python code, pickles, custom Hub code, or implicit downloads.

```text
python -m experiments.adapter.train40 --snapshot MODEL_DIR --manifest MANIFEST --model-id MODEL_ID --revision FULL_REVISION
```

With an approved, already-provisioned local runtime, add `--run --output NEW_RUN_DIR` to request the hardware smoke test. Nothing installs dependencies for you. The output parent must exist, outside the snapshot. One physical NVIDIA GPU (index 0), confirmed AC power, GPU temperature below 78°C, at least 3,600 MiB initial and 256 MiB continuing free VRAM, 6,144 MiB available system RAM, and 2,048 MiB free output disk are required. Failing a check refuses the run, not falls back.

The run probes a real NF4 forward/backward CUDA operation before loading a model. It uses NF4 double quantization, FP16 compute, gradient checkpointing, batch one, up to 512 input tokens, and AdamW on rank-8 Q/V LoRA weights only. It permits one 12-step run on the training split, then counts correct results on 12 validation rows. It never reads held-out rows or produces a Sprint 41 evaluation record. Load and training have separate cooperative five-minute checks; they cannot interrupt an in-flight kernel or synchronous model load. An overrun cannot publish a successful result.

A successful run saves exactly two adapter loader files under `NEW_RUN_DIR/adapter` and a separate `NEW_RUN_DIR/report.json`, after re-verifying the snapshot and confirming the locally reloaded adapter reproduces every validation prediction on the same in-memory base. This checks the loader artifact without loading a second base model. The adapter names the declared model ID and revision, not the machine's snapshot path. Reports record loader-file hashes and smoke results; these results do not establish model quality, laptop fit, or readiness to promote. No registry changes.

## Verification boundary

CPU-only tests exercise metadata, code/file restrictions, output placement, machine-independent adapter metadata, resource thresholds, and the no-GPU refusal. This change does not install or exercise a CUDA runtime and does not establish whether an RTX 3050 can fit the trial.
