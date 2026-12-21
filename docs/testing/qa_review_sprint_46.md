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
