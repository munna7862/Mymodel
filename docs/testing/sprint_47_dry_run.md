# Sprint 47 offline learning rehearsal

From the repository root with the locked development environment already provisioned, run

```sh
uv run --offline --locked pytest -q tests/integration/test_sprint_47_dry_run.py
```

Expect one passing test. It uses a temporary working directory, a fake ready governor and trainer, and synthetic correction fixtures. Consent starts off. A one-day grant permits one cycle. The held-out guard drops one copied prompt, three rows reach the trainer, and the ledger records one claim and a later cap refusal. Revocation disables the next attempt.

The scheduler stages two dummy files. The candidate registry copies them to a separate directory and keeps the candidate registered. The test hashes that copy and explicitly passes its digest to the Sprint 41 fixture scorer. Import checks the pinned SmolLM2-135M inputs and scoring consistency. The caller checks the artifact binding. Import alone cannot establish which adapter produced predictions. Substituting the registered digest into another artifact’s report fails audit.

The oracle predictions, hardware labels and scorecards are synthetic. No model, provider or GPU runs. Separate passing policy fixtures exercise the default activation refusal. The temporary champion pointer and manifest must remain byte-identical. The test checks repository `models/` and `runs/` for changes. A pass establishes no training quality, hardware fit or permission to promote.

## Operator controls outside the test

These commands use the current workspace. Real consent and any promotion are separate owner decisions.

- `uv run --locked nova learning status --json` reads consent and ledger status.
- `uv run --locked nova learning enable --by Munna --days 1 --sources VERIFIED_CORRECTION --allow-synthetic --max-cycles-per-day 1` prompts before writing a scoped grant. It does not start a cycle.
- `uv run --locked nova learning disable` revokes consent. Running training checks consent at step boundaries.
- Once the lock doctor is available in the installed revision, `uv run --locked nova doctor locks` inspects locks without requesting repair.
