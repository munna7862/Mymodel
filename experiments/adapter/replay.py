"""Replay a legacy SmolLM2-135M evaluation locally without publishing a new record."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Sequence

from nova.evaluation import run_record as records

from . import evaluate as harness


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


def _read_record(path: Path, dataset: Path) -> dict:
    record = records.load_record(path)
    if not isinstance(record, dict) or not isinstance(record.get("base"), dict):
        raise Refusal("Missing evaluation record or base identity.")
    if records.canonical(record["base"]) != records.canonical(records.PINNED_BASE):
        raise Refusal("Only the exact legacy SmolLM2-135M base is supported.")
    records.verify_record(record, dataset)
    if (record["base"]["revision"] != harness.REVISION
            or record["base"]["files"] != harness.HASHES):
        raise Refusal("The local harness uses a different base snapshot.")
    benchmark = record["benchmark"]
    split = benchmark["split"]
    if (benchmark["split_sha256"] != harness.PINNED_TESTS[split]
            or benchmark["prompts_sha256"] != harness.PINNED_PROMPTS[split]):
        raise Refusal("Replay and record benchmark identities differ.")
    return record


def replay(path: Path, dataset: Path, adapter: Path | None = None) -> dict:
    """Compare choices by id. A match says nothing about the origin of the recorded predictions."""
    for local in (path, dataset, adapter):
        if local is not None and (local.as_posix().startswith("//") or str(local).startswith("\\\\")):
            raise Refusal("Network paths are unsupported.")
    record = _read_record(path, dataset)
    split = record["benchmark"]["split"]
    expected = record["adapter_sha256"]
    _check_adapter(adapter, expected)
    # The shared loader validates all four base files and uses local files only.
    scorer, runtime, tokens = harness.torch_scorer(adapter)
    if tokens != record["base"]["choice_token_ids"]:
        raise Refusal("Loaded choice tokens differ from the recorded A/B/N order.")
    logits: list[Sequence[float]] = []

    def capture(prompts: Sequence[str]) -> list[Sequence[float]]:
        _check_adapter(adapter, expected)
        logits.extend(scorer(prompts))
        return logits

    # The harness pins rendered prompts, checks finite triples and resolves ties itself.
    fresh = harness.evaluate(split, capture, adapter_sha256=expected, runtime=runtime,
                             choice_token_ids=tokens)
    _check_adapter(adapter, expected)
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
        "run_id": record["run_id"], "device": runtime["device"], "split": split,
        "compared": len(logits), "mismatches": mismatches,
    }


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal("Expected RECORD --dataset DIR [--adapter DIR].")


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("record", type=Path)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--adapter", type=Path)
    try:
        args = parser.parse_args(argv)
        result = replay(args.record, args.dataset, args.adapter)
    except (Refusal, records.RunRecordError) as exc:
        result = {"status": "refused", "reason": str(exc)}
    except Exception:
        # Model libraries and malformed inputs can include local paths or input data in exceptions.
        result = {"status": "refused", "reason": "Check the record, local model files and replay environment."}
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    return {"match": 0, "mismatch": 1, "refused": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
