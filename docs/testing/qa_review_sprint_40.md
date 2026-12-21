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

The automated CPU-only tests cover metadata, file restrictions, output placement, resource thresholds, autocast scope and the no-GPU refusal. They use mocks for precision checks and never exercise CUDA. The manual laptop trial below measured GPU memory use.

The 12-step smoke test uses FP16 autocast without gradient scaling. Gradient clipping rejects a nonfinite norm, which the CLI reports as `local_operation_failed`. Small gradients can still underflow to zero. Before extending training, evaluate gradient scaling and add a specific diagnostic for nonfinite gradients.

## RTX 3050 laptop smoke result

The original forward pass failed before the first update when FP32 hidden states reached the tied FP16 output head. CUDA FP16 autocast now covers only the forward pass. The runner converts selected logits to FP32 before checking finiteness and computing loss.

The offline trial on commit `52edfa5` with the inline autocast fix used `Qwen/Qwen2.5-3B-Instruct` at `aa8e72537993ba99e69dfaafa59ed015b17504d1`. The runner used PyTorch 2.7.1+cu126, CUDA 12.6 and bitsandbytes 0.48.2 on an NVIDIA GeForce RTX 3050 6 GB Laptop GPU.

| Measurement | Result |
| --- | --- |
| NF4 double-quantized training | 12 of 12 steps |
| First and last training loss | 7.3445 and 0.5413 |
| Validation | 5 of 12 correct |
| Reload | All 12 validation predictions matched |
| Peak CUDA reserved | 3,376 MiB |
| Free VRAM at start and end | 5,285 and 3,020 MiB |
| Free system RAM at start and end | 8,204 and 7,043 MiB |
| GPU temperature at start and end | 41°C and 52°C |

The snapshot passed repeat verification. The adapter stayed local and inactive. This smoke run did not measure the base model or use held-out examples. It provides no estimate of improvement over baseline.

The full run above predates PR #58 (`29911af`) and the extraction of `_choice_logits` in `50d72c8`. PR #58 left the adapter code unchanged. A separate synthetic CUDA check of the extracted helper reproduced the mixed-dtype error without autocast and verified FP32 choice logits, finite backward gradients and matching inference output with the helper.
