# Sprint 46 | Approved base profiles review

**Evaluation records can now describe a base other than the 135M pilot model, but only one that has been added to a checked-in list by a reviewed change.** No such base is added in this sprint.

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
