# Sprint 46 | Approved base profiles review

Evaluation records can describe a base other than the default SmolLM2-135M pilot when a reviewed change adds it to both approval lists.

## Qwen 3B evaluation profile

The opt-in profile `qwen2.5-3b` pins [Qwen/Qwen2.5-3B-Instruct](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/tree/aa8e72537993ba99e69dfaafa59ed015b17504d1). The offline proposal matched the external manifest for nine files, including both safetensors shards. The tokenizer returned IDs 362, 425 and 451 for the space-prefixed A, B and N choices in order. The regression tests use a synthetic scorer and do not establish a baseline score.

The CUDA evaluator loads FP16 weights. The 3,085,938,688 parameters alone need about 5,886 MiB before runtime overhead, activations and logits. The Sprint 40 trial used 4-bit weights, so its memory measurements cannot establish that this evaluator fits on a 6 GB GPU. Check capacity and resource safeguards before any run. Profile approval covers evaluation only and leaves training, promotion and activation unchanged.

[Plan](../../planning/sprints/sprint_46_plan.md) · [Tests](test_cases_catalog_sprint_46.md)

## How a base gets added

On the machine that holds the snapshot, run the proposal command with an external manifest:

    uv run --offline --locked --project experiments/adapter python -m experiments.adapter.evaluate \
        --propose-profile qwen2.5-3b --snapshot SNAPSHOT_DIR --manifest MANIFEST.json \
        --model-id MODEL_ID --revision FULL_REVISION

It prints one JSON entry. Copy it into both `experiments/adapter/evaluate.py` and `src/nova/evaluation/run_record.py` (`APPROVED_BASES`) in a pull request; a test keeps the two equal. Then evaluate with `--base-profile NAME --snapshot SNAPSHOT_DIR`.

## Limits

- A profile proves which files were loaded, not that the model behaves well. Records stay reproducibility evidence only, exactly as in Sprint 41; nothing here enables activation or promotion.
- The proposal runs the Sprint 40 snapshot gate (`train40.verify_snapshot`) before any tokenizer code: external manifest, exact file set, sizes and digests, only known metadata and safetensors weights, a consistent shard index, no custom-code config, and a Qwen2 architecture inside the 3B envelope. Other model families need their own gate before they can be proposed.
- A record path is checked against the snapshot and adapter after resolving its deepest existing folder strictly, so a new file inside a supplied snapshot (including through links or Windows short names) is refused. The base files are checked again after scoring; a change stops publication.
- Choice ids are derived from the snapshot's tokenizer on the benchmark's own prompts; a tokenizer whose choices aren't single tokens in context is refused.
- The 135M base is accepted only in its Sprint 41 form, so existing records keep their digests.
- Removing a profile from the list makes its stored records fail the registry audit.

## Guarded NF4 scoring on a laptop

The optional `--nf4` flag selects a separate inference path for the pinned Qwen profile. The other CLI modes retain their original loading behavior. Use a fresh destination in a dedicated output directory shared by all local pilot and NF4 jobs. Their SQLite lock serializes jobs in that directory only.

```text
python -m experiments.adapter.evaluate --nf4 --base-profile qwen2.5-3b --snapshot MODEL_DIR --split test_ood --out runs/qwen-base-ood.json
```

Use the pre-provisioned offline adapter environment with CUDA PyTorch, Transformers, bitsandbytes and psutil. No downloads, fallback to CPU, full-precision retry or automatic installs occur on this path. The evaluator verifies the local snapshot before importing model dependencies and checks it again before publishing. The record must be outside the inputs and its destination must be new.

Both base and adapter scoring use double-quantized NF4, FP16 compute, batch size one, a 512-token limit and only the last token's logits. The scorer checks A/B/N token boundaries in context and converts the selected logits to FP32. For a separately authorized adapter comparison, use the same command with a different output and `--adapter ADAPTER_DIR`. This loads a matching Sprint 40 LoRA for inference in the scoring process only. It does not train, merge, register, deploy or promote a model.

The Sprint 40 resource checks require AC power, a stable GPU identity, temperature below 78°C, at least 3,600 MiB free VRAM initially and 256 MiB thereafter, 6,144 MiB available RAM and 2,048 MiB of output disk space. The runner probes a real NF4 forward pass, checks each prompt before and after inference and checks again before publication. Loading and scoring each have a cooperative 300-second limit. The scoring budget includes final file verification. Checks cannot interrupt an in-flight kernel or model load.

For a comparison, match the frozen split, prompt digest, base profile, evaluator and NF4 source hashes, device, library versions, quantization, batch size and token limit. The verifier recomputes scores from predictions and checks NF4 metadata. A self-digest provides consistency, not proof of hardware execution. The 12-row training smoke validation uses a different dataset and cannot be compared with a held-out score.

### Base-only laptop check

Run `c5769be0eeaaa79549d463f8` used the pinned Qwen profile on an RTX 3050 Laptop GPU with PyTorch 2.7.1+cu126 and bitsandbytes 0.48.2. The independent record verifier recomputed the scores for all 384 `test_ood` prompts. The base chose N (neither) 372 times. It answered 135 prompts correctly (35.16%), seven more than always choosing N on this split.

| Slice | Correct | Total |
| --- | ---: | ---: |
| Missing information | 64 | 64 |
| Conflicting sources | 64 | 64 |
| Prefix distractor | 4 | 128 |
| Property switch | 3 | 128 |

This run evaluated only the base. An adapter comparison requires a separate matching record.
