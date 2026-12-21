"""Replay an evaluation record locally without publishing a new record.

Sprint 45 replays Sprint 41-form records against the pinned SmolLM2-135M snapshot. Sprint 48 adds
records for other approved base profiles (Sprint 46) via ``--snapshot DIR`` and guarded NF4 records
(PR #62) via ``--nf4``. Replay never writes files, updates the registry, or activates an adapter.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Sequence

from nova.evaluation import run_record as records

from . import evaluate as harness

NF4_MODE = "nf4_double_fp16"


class Refusal(ValueError):
    """Only fixed, operator-facing messages may cross the CLI boundary."""


def _check_adapter(adapter: Path | None, expected: str | None) -> None:
    if expected is None:
        if adapter is not None:
            raise Refusal("A base-only record cannot use an adapter.")
        return
    if adapter is None:
        raise Refusal("The recorded adapter requires an explicit local --adapter directory.")
    try:
        harness.require_adapter_shape(adapter)
        for name in harness.FILES:
            item = adapter / name
            if item.is_symlink() or not item.is_file() or not item.stat().st_size:
                raise ValueError("Invalid loader file")
        actual = harness.artifact_sha256(adapter)
    except (OSError, ValueError) as exc:
        raise Refusal("Expected a local two-file adapter directory.") from exc
    if actual != expected:
        raise Refusal("Adapter digest differs from the record.")


def _check_snapshot(snapshot: Path, files: dict) -> None:
    try:
        harness.validate_snapshot(snapshot, files)
    except (OSError, ValueError) as exc:
        raise Refusal("The local snapshot differs from the record's base profile.") from exc


def _nf4_source_sha256(nf4_module) -> str:
    return hashlib.sha256(Path(nf4_module.__file__).read_bytes()).hexdigest()


def _read_record(path: Path, dataset: Path, snapshot: Path | None, use_nf4: bool) -> tuple[dict, str, bool]:
    record = records.load_record(path)
    if not isinstance(record, dict) or not isinstance(record.get("base"), dict):
        raise Refusal("Missing evaluation record or base identity.")
    records.verify_record(record, dataset)
    profile = records.base_profile(record["base"])
    record_is_nf4 = record["runtime"].get("quantization") == NF4_MODE
    if profile == records.LEGACY_PROFILE:
        if snapshot is not None:
            raise Refusal("The 135M base replays from the pinned local snapshot; omit --snapshot.")
        if use_nf4:
            raise Refusal("--nf4 can only replay an NF4 evaluation record.")
        if (record["base"]["revision"] != harness.REVISION
                or record["base"]["files"] != harness.HASHES):
            raise Refusal("The local harness uses a different base snapshot.")
    else:
        if snapshot is None:
            raise Refusal("This record's base profile requires an explicit local --snapshot directory.")
        if (harness.APPROVED_BASES.get(profile) != records.APPROVED_BASES[profile]
                or records.canonical(record["base"]) != records.canonical(harness.profile_base(profile))):
            raise Refusal("The local harness and verifier disagree about this base profile.")
        if record_is_nf4 and not use_nf4:
            raise Refusal("This NF4 record requires --nf4 replay.")
        if not record_is_nf4 and use_nf4:
            raise Refusal("--nf4 can only replay an NF4 evaluation record.")
    benchmark = record["benchmark"]
    split = benchmark["split"]
    if (benchmark["split_sha256"] != harness.PINNED_TESTS.get(split)
            or benchmark["prompts_sha256"] != harness.PINNED_PROMPTS.get(split)):
        raise Refusal("Replay and record benchmark identities differ.")
    return record, profile, record_is_nf4


def replay(
    path: Path,
    dataset: Path,
    adapter: Path | None = None,
    snapshot: Path | None = None,
    *,
    use_nf4: bool = False,
) -> dict:
    """Compare choices by id. A match says nothing about the origin of the recorded predictions."""
    for local in (path, dataset, adapter, snapshot):
        if local is not None and (local.as_posix().startswith("//") or str(local).startswith("\\\\")):
            raise Refusal("Network paths are unsupported.")
    record, profile, record_is_nf4 = _read_record(path, dataset, snapshot, use_nf4)
    split = record["benchmark"]["split"]
    expected = record["adapter_sha256"]
    _check_adapter(adapter, expected)
    legacy = profile == records.LEGACY_PROFILE
    files = None if legacy else harness.APPROVED_BASES[profile]["files"]
    guard = None
    nf4_module = None

    if legacy:
        # The shared loader validates all four base files and uses local files only.
        scorer, runtime, tokens = harness.torch_scorer(adapter)
    elif record_is_nf4:
        _check_snapshot(snapshot, files)
        from . import nf4 as nf4_module

        recorded_nf4_sha = record["runtime"]["nf4_source_sha256"]
        if _nf4_source_sha256(nf4_module) != recorded_nf4_sha:
            raise Refusal("Local NF4 scorer differs from the record's nf4_source_sha256.")
        try:
            scorer, runtime, tokens, guard = nf4_module.load(
                snapshot, adapter, path, harness.APPROVED_BASES[profile], harness.check_choice_boundaries,
            )
        except nf4_module.Refused as exc:
            raise Refusal(f"NF4 replay refused: {exc}") from None
        if (runtime.get("quantization") != NF4_MODE
                or runtime.get("nf4_source_sha256") != recorded_nf4_sha):
            raise Refusal("Loaded NF4 runtime metadata differs from the record.")
    else:
        _check_snapshot(snapshot, files)
        scorer, runtime, tokens = harness.torch_scorer(adapter, base_dir=snapshot, files=files)
        if runtime.get("quantization") == NF4_MODE:
            raise Refusal("Non-NF4 replay returned unexpected NF4 runtime metadata.")

    if tokens != record["base"]["choice_token_ids"]:
        raise Refusal("Loaded choice tokens differ from the recorded A/B/N order.")
    logits: list[Sequence[float]] = []

    def capture(prompts: Sequence[str]) -> list[Sequence[float]]:
        _check_adapter(adapter, expected)
        if record_is_nf4:
            try:
                logits.extend(scorer(prompts))
            except nf4_module.Refused as exc:
                raise Refusal(f"NF4 replay refused: {exc}") from None
        else:
            logits.extend(scorer(prompts))
        return logits

    # The harness pins rendered prompts, checks finite triples and resolves ties itself.
    fresh = harness.evaluate(
        split, capture, adapter_sha256=expected, runtime=runtime,
        choice_token_ids=tokens, profile=None if legacy else profile,
    )
    _check_adapter(adapter, expected)
    if not legacy:
        _check_snapshot(snapshot, files)
    if guard is not None:
        try:
            guard()
        except nf4_module.Refused as exc:
            raise Refusal(f"NF4 replay refused: {exc}") from None
    if records.canonical(fresh["base"]) != records.canonical(record["base"]):
        raise Refusal("The replay base differs from the record.")

    original = {row["id"]: row["choice"] for row in record["predictions"]}
    mismatches = []
    for row, triple in zip(fresh["predictions"], logits, strict=True):
        row_id = row["id"]
        previous = original.pop(row_id)
        if previous != row["choice"]:
            first, second, _ = sorted(triple, reverse=True)
            margin = first - second
            if not math.isfinite(margin):
                raise Refusal("The replay logit margin is not finite.")
            mismatches.append({"id": row_id, "recorded": previous, "replayed": row["choice"],
                               "margin": margin})
    if original:
        raise Refusal("Replay did not cover the whole recorded split.")
    return {
        "status": "mismatch" if mismatches else "match",
        "run_id": record["run_id"],
        "device": runtime["device"],
        "split": split,
        "base_profile": profile,
        "quantization": runtime.get("quantization"),
        "compared": len(logits),
        "mismatches": mismatches,
    }


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal("Expected RECORD --dataset DIR [--adapter DIR] [--snapshot DIR] [--nf4].")


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("record", type=Path)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--nf4", action="store_true", help="Replay a guarded NF4 evaluation record")
    try:
        args = parser.parse_args(argv)
        result = replay(args.record, args.dataset, args.adapter, args.snapshot, use_nf4=args.nf4)
    except (Refusal, records.RunRecordError) as exc:
        result = {"status": "refused", "reason": str(exc)}
    except Exception:
        # Model libraries and malformed inputs can include local paths or input data in exceptions.
        result = {"status": "refused", "reason": "Check the record, local model files and replay environment."}
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    return {"match": 0, "mismatch": 1, "refused": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
