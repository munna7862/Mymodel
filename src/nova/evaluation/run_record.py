"""Sprint 41: verify independent evaluation run records before they can support promotion.

A run record is written by ``experiments/adapter/evaluate.py`` after scoring a model on one frozen
Sprint 38 test split. This module never trusts the record's own scores: it checks the record's
self-digest, checks the split file against the pinned digest, recomputes every score from the
stored predictions and only then builds an ``EvaluationReport`` with
``evidence_source="controlled_evaluation"``. Errors never echo record content.

The family scoring below is an independent re-implementation of ``experiments.adapter.evidence.score``;
a cross-check test keeps the two in agreement. Nothing here imports from ``experiments/``.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import random
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from nova.evaluation.evaluator import DimensionScore, EvaluationReport

SCHEMA = "nova.evaluation_run/1"
BENCHMARK = "sprint38_evidence"
BENCHMARK_VERSION = 1
SLICES = ("property_switch", "prefix_distractor", "conflict", "missing")
CHOICES = ("A", "B", "N")
SOURCE_SELECTION = "source_selection"
# Must equal experiments.adapter.evidence.PINNED_TESTS (cross-checked in tests).
PINNED_SPLITS: Dict[str, str] = {
    "test_iid": "41e1b2657972d04e13c410ac4a16a32ae75d6d9e0400b1e0664ae9528bca4d19",
    "test_ood": "ddd488d3bc21250dde574c2dd79d693c5805954a66c76caa81dca3cff7cfeb99",
}
# Digest of the exact model-visible prompts, as canonical [{"id", "prompt"}] in row order.
PINNED_PROMPTS: Dict[str, str] = {
    "test_iid": "af4b94617e12ce10552675026bcba8da83c11f6ae11beaeba63fc5929f3c8eb3",
    "test_ood": "07a71c0c04859cf7d058eee84662c2996b3e7a22f155cb4fbac8ffd9b0f19a3f",
}
# Independently pinned evaluation inputs (cross-checked against experiments/adapter/pilot.py in tests).
PINNED_BASE = {
    "revision": "12fd25f77366fa6b3b4b768ec3050bf629380bac",
    "files": {
        "config.json": "8eb740e8bbe4cff95ea7b4588d17a2432deb16e8075bc5828ff7ba9be94d982a",
        "tokenizer.json": "9ca9acddb6525a194ec8ac7a87f24fbba7232a9a15ffa1af0c1224fcd888e47c",
        "tokenizer_config.json": "4ec77d44f62efeb38d7e044a1db318f6a939438425312dfa333b8382dbad98df",
        "model.safetensors": "5af571cbf074e6d21a03528d2330792e532ca608f24ac70a143f6b369968ab8c",
    },
    # Token ids for " A", " B", " N" in this order (Sprint 37 report). Reordered ids would swap labels.
    "choice_token_ids": [330, 389, 442],
}
# Sprint 46: approved base profiles. A record written by Sprint 41 carries PINNED_BASE exactly (no
# profile name) and verifies only as the 135M profile; the 135M base is accepted in that form only. A
# record for any other approved base names its profile and must equal {"profile": name, **APPROVED_BASES[name]}. Adding a profile is a reviewed code change; the values come
# from `evaluate.py --propose-profile` run against a verified snapshot on the operator's machine.
LEGACY_PROFILE = "smollm2-135m"
APPROVED_BASES: Dict[str, Dict[str, Any]] = {
    LEGACY_PROFILE: {"model_id": "HuggingFaceTB/SmolLM2-135M-Instruct", **PINNED_BASE},
    "qwen2.5-3b": {
        "model_id": "Qwen/Qwen2.5-3B-Instruct",
        "revision": "aa8e72537993ba99e69dfaafa59ed015b17504d1",
        "choice_token_ids": [362, 425, 451],
        "files": {
            "config.json": "eed00b17e22553979d090fa492e587e92885e328914c8e0b0b78f0a0d3576b3b",
            "generation_config.json": "ea35dfb6fc5051b01114f9b995820d55dab01ed33ee490f6378b442af82c09f9",
            "merges.txt": "599bab54075088774b1733fde865d5bd747cbcc7a547c5bc12610e874e26f5e3",
            "model-00001-of-00002.safetensors": "67347b23fb4165b652eb6611f5e1f2a06dfcddba8e909df1b2b0b1857bee06c2",
            "model-00002-of-00002.safetensors": "a40d941d0e7e0b966ad8b62bb6d6b7c88cce1299197b599d9d0a4ce59aabfc1d",
            "model.safetensors.index.json": "bc8aaa0c87d4335177e01c765f1de0db81661c67c1a72fbfb0d521b09f5ddc56",
            "tokenizer.json": "c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539",
            "tokenizer_config.json": "5b5d4f65d0acd3b2d56a35b56d374a36cbc1c8fa5cf3b3febbbfabf22f359583",
            "vocab.json": "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
        },
    },
}
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_RUN_ID = re.compile(r"^[0-9a-f]{24}$")
_FIELDS = {
    "schema", "run_id", "evaluator", "base", "adapter_sha256", "benchmark", "runtime",
    "predictions", "scores", "started_utc", "finished_utc", "record_sha256",
}


class RunRecordError(ValueError):
    """A run record failed verification. Messages name the check, never the record's content."""


def canonical(value: Any) -> bytes:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return (unicodedata.normalize("NFC", raw) + "\n").encode("utf-8")


def record_digest(record: Dict[str, Any]) -> str:
    """SHA-256 of the record without its run id and digest; the run id is the digest's first 24 hex."""
    return hashlib.sha256(canonical({k: v for k, v in record.items()
                                     if k not in ("record_sha256", "run_id")})).hexdigest()


def load_split(dataset_dir: Union[str, Path], split: str) -> List[Dict[str, Any]]:
    """Load a frozen split exported by Sprint 38 and check it against the pinned digest."""
    if split not in PINNED_SPLITS:
        raise RunRecordError("Only the frozen held-out splits can be used for evaluation.")
    path = Path(dataset_dir) / f"{split}.json"
    try:
        data = path.read_bytes()
    except OSError:
        raise RunRecordError("Held-out split file is missing.")
    if hashlib.sha256(data).hexdigest() != PINNED_SPLITS[split]:
        raise RunRecordError("Held-out split file does not match its pinned digest.")
    return json.loads(data)


def score_split(rows: List[Dict[str, Any]], choices: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """Family-level scoring: one wrong member fails its whole family; intervals resample families."""
    result: Dict[str, Dict[str, Any]] = {}
    for kind in SLICES:
        members = [r for r in rows if r["slice"] == kind]
        if not members:
            raise RunRecordError("A benchmark slice is missing.")
        groups: Dict[str, List[bool]] = defaultdict(list)
        pairs: Dict[tuple, List[bool]] = defaultdict(list)
        for row in members:
            correct = choices[row["id"]] == row["choice"]
            groups[row["family"]].append(correct)
            pairs[(row["family"], row["entity"], row["property"])].append(correct)
        families = [all(groups[key]) for key in sorted(groups)]
        rng = random.Random(3801)
        draws = sorted(sum(rng.choices(families, k=len(families))) / len(families) for _ in range(1000))
        result[kind] = {
            "prompts": len(members),
            "accuracy": sum(map(sum, groups.values())) / len(members),
            "both_orders": sum(map(all, pairs.values())) / len(pairs),
            "families": len(families),
            "complete_groups": sum(families) / len(families),
            "family_bootstrap_95": [draws[24], draws[975]],
            "choice_counts": dict(Counter(choices[r["id"]] for r in members)),
        }
    return result


def base_profile(base: Any, approved: Optional[Dict[str, Dict[str, Any]]] = None) -> str:
    """Name of the approved base profile a record's ``base`` matches exactly, or raise."""
    approved = APPROVED_BASES if approved is None else approved
    if canonical(base) == canonical(PINNED_BASE):
        return LEGACY_PROFILE
    if type(base) is not dict or "profile" not in base:
        raise RunRecordError("Base model, revision or choice tokens differ from the pinned evaluation inputs.")
    name = base["profile"]
    if not isinstance(name, str) or name not in approved or name == LEGACY_PROFILE:
        raise RunRecordError("Base model profile is not an approved evaluation base.")
    if canonical(base) != canonical({"profile": name, **approved[name]}):
        raise RunRecordError("Base model, revision or choice tokens differ from the approved profile.")
    return name


def _parse_time(value: Any) -> datetime.datetime:
    if not isinstance(value, str):
        raise RunRecordError("Run timestamps are invalid.")
    try:
        parsed = datetime.datetime.fromisoformat(value)
    except ValueError:
        raise RunRecordError("Run timestamps are invalid.")
    if parsed.tzinfo is None:
        raise RunRecordError("Run timestamps must include a time zone.")
    return parsed


def verify_record(record: Any, dataset_dir: Union[str, Path]) -> Dict[str, Any]:
    """Check a run record completely. Returns it unchanged when every check passes."""
    if type(record) is not dict or set(record) != _FIELDS:
        raise RunRecordError("Run record fields are not the expected schema.")
    if record["schema"] != SCHEMA:
        raise RunRecordError("Unsupported run record schema.")
    if not isinstance(record["record_sha256"], str) or record["record_sha256"] != record_digest(record):
        raise RunRecordError("Run record self-digest does not match its content.")
    if not isinstance(record["run_id"], str) or not _RUN_ID.match(record["run_id"]):
        raise RunRecordError("Run id is invalid.")
    if record["run_id"] != record["record_sha256"][:24]:
        raise RunRecordError("Run id is not derived from the record digest.")
    adapter = record["adapter_sha256"]
    if adapter is not None and (not isinstance(adapter, str) or not _HEX64.match(adapter)):
        raise RunRecordError("Adapter digest is invalid.")
    evaluator = record["evaluator"]
    if (type(evaluator) is not dict or evaluator.get("name") != "experiments.adapter.evaluate"
            or not isinstance(evaluator.get("source_sha256"), str)
            or not _HEX64.match(evaluator["source_sha256"])):
        raise RunRecordError("Evaluator identity is invalid.")
    profile = base_profile(record["base"])
    runtime = record["runtime"]
    if type(runtime) is not dict or not isinstance(runtime.get("device"), str) or not runtime["device"].strip():
        raise RunRecordError("Runtime device is missing.")
    if {"quantization", "nf4_source_sha256", "bitsandbytes"}.intersection(runtime):
        if (profile != "qwen2.5-3b" or runtime.get("quantization") != "nf4_double_fp16"
                or not runtime["device"].startswith("cuda:0 ")
                or not all(isinstance(runtime.get(k), str) and runtime[k].strip()
                           for k in ("torch", "cuda", "bitsandbytes"))
                or type(runtime.get("batch_size")) is not int or runtime["batch_size"] != 1
                or type(runtime.get("max_tokens")) is not int or runtime["max_tokens"] != 512
                or not isinstance(runtime.get("nf4_source_sha256"), str)
                or not _HEX64.fullmatch(runtime["nf4_source_sha256"])):
            raise RunRecordError("Invalid NF4 runtime metadata.")
    benchmark = record["benchmark"]
    if (type(benchmark) is not dict or benchmark.get("name") != BENCHMARK
            or benchmark.get("version") != BENCHMARK_VERSION or benchmark.get("split") not in PINNED_SPLITS
            or benchmark.get("split_sha256") != PINNED_SPLITS[benchmark["split"]]
            or benchmark.get("prompts_sha256") != PINNED_PROMPTS[benchmark["split"]]):
        raise RunRecordError("Benchmark identity does not match a frozen held-out split.")
    started, finished = _parse_time(record["started_utc"]), _parse_time(record["finished_utc"])
    if not finished > started:
        raise RunRecordError("Run must finish after it starts.")

    rows = load_split(dataset_dir, benchmark["split"])
    predictions = record["predictions"]
    if type(predictions) is not list:
        raise RunRecordError("Predictions are invalid.")
    choices: Dict[str, str] = {}
    for item in predictions:
        if (type(item) is not dict or set(item) != {"id", "choice"} or type(item["id"]) is not str
                or item["choice"] not in CHOICES or item["id"] in choices):
            raise RunRecordError("Predictions are invalid or duplicated.")
        choices[item["id"]] = item["choice"]
    if set(choices) != {r["id"] for r in rows}:
        raise RunRecordError("Predictions do not cover exactly the evaluated split.")
    if canonical(record["scores"]) != canonical(score_split(rows, choices)):
        raise RunRecordError("Recorded scores do not match the stored predictions.")
    return record


def report_from_record(record: Dict[str, Any], model_name: str) -> EvaluationReport:
    """Build the promotion-facing report from an already verified record."""
    scores = record["scores"]
    prompts = sum(s["prompts"] for s in scores.values())
    correct = sum(round(s["accuracy"] * s["prompts"]) for s in scores.values())
    families = sum(s["families"] for s in scores.values())
    complete = sum(round(s["complete_groups"] * s["families"]) for s in scores.values())
    strict = complete / families
    duration = (_parse_time(record["finished_utc"]) - _parse_time(record["started_utc"])).total_seconds() * 1000.0
    if not (math.isfinite(duration) and duration > 0):
        raise RunRecordError("Run duration is invalid.")
    return EvaluationReport(
        report_id=f"eval_{record['run_id']}",
        model_name=model_name,
        evaluator_version=SCHEMA,
        benchmark_hash=record["benchmark"]["split_sha256"],
        total_cases=prompts,
        passed_cases=correct,
        overall_score=strict,
        dimension_scores={SOURCE_SELECTION: DimensionScore(
            dimension=SOURCE_SELECTION, total_cases=families, passed_cases=complete, score=strict,
        )},
        total_duration_ms=duration,
        model_artifact_sha256=record["adapter_sha256"],
        evidence_source="controlled_evaluation",
        evaluation_device=record["runtime"]["device"],
    )


def load_record(path: Union[str, Path]) -> Dict[str, Any]:
    try:
        data = Path(path).read_bytes()
    except OSError:
        raise RunRecordError("Run record file is missing.")
    try:
        record = json.loads(data)
    except (UnicodeDecodeError, ValueError):
        raise RunRecordError("Run record is not valid JSON.")
    if type(record) is dict and isinstance(record.get("record_sha256"), str) and data != canonical(record):
        raise RunRecordError("Run record file is not in canonical form.")
    return record


def matches_report(record: Dict[str, Any], report: EvaluationReport) -> bool:
    """True when a promotion-facing report carries exactly what its verified record supports."""
    expected = report_from_record(record, report.model_name)
    keys = ("report_id", "benchmark_hash", "total_cases", "passed_cases", "overall_score",
            "model_artifact_sha256", "evidence_source", "evaluation_device", "total_duration_ms")
    if any(getattr(expected, k) != getattr(report, k) for k in keys):
        return False
    return ({k: v.model_dump() for k, v in expected.dimension_scores.items()}
            == {k: v.model_dump() for k, v in report.dimension_scores.items()})
