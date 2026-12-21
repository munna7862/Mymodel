"""Shared evaluation, base-profile, and promotion helpers for unit/integration tests."""
from __future__ import annotations

import datetime
import hashlib
from pathlib import Path
from typing import Callable, Optional, Sequence

from experiments.adapter import evaluate as harness
from experiments.adapter import evidence as ev
from nova.evaluation import run_record as rr
from nova.evaluation.benchmark import EvaluationDimension
from nova.evaluation.evaluator import (
    CandidateComparisonReport,
    DimensionScore,
    EvaluationReport,
    EvaluationVerdict,
)

# ---------------------------------------------------------------- Sprint 41 evaluation helpers
GPU = {"device": "cuda:0 NVIDIA GeForce RTX 3050", "torch": "fake", "cuda": "12.6"}
ROWS = ev.generate()
BY_PROMPT = {row.prompt(): row for rows in ROWS.values() for row in rows}
TOKENS = [330, 389, 442]


def oracle(prompts: Sequence[str]) -> list[list[float]]:
    return [[1.0 if c == BY_PROMPT[p].choice else 0.0 for c in "ABN"] for p in prompts]


def always_a(prompts: Sequence[str]) -> list[list[float]]:
    return [[1.0, 0.0, 0.0] for _ in prompts]


def ticking_clock() -> Callable[[], datetime.datetime]:
    moments = iter([
        datetime.datetime(2026, 12, 20, 18, 0, tzinfo=datetime.timezone.utc),
        datetime.datetime(2026, 12, 20, 18, 0, 5, tzinfo=datetime.timezone.utc),
    ])
    return lambda: next(moments)


def run(
    split: str = "test_ood",
    scorer: harness.Scorer = oracle,
    adapter: Optional[str] = None,
    runtime: Optional[dict] = None,
    tokens: Optional[Sequence[int]] = None,
    profile: Optional[str] = None,
    clock: Optional[Callable[[], datetime.datetime]] = None,
) -> dict:
    return harness.evaluate(
        split,
        scorer,
        adapter_sha256=adapter,
        runtime=dict(GPU if runtime is None else runtime),
        choice_token_ids=list(TOKENS if tokens is None else tokens),
        clock=ticking_clock() if clock is None else clock,
        profile=profile,
    )


def reseal(record: dict) -> dict:
    """Re-digest a tampered record, as an attacker editing the file would."""
    body = {k: v for k, v in record.items() if k not in ("run_id", "record_sha256")}
    digest = hashlib.sha256(rr.canonical(body)).hexdigest()
    return {**body, "run_id": digest[:24], "record_sha256": digest}


def adapter_dir(tmp_path: Path, name: str = "cand", payload: bytes = b"weights") -> Path:
    folder = tmp_path / name
    folder.mkdir()
    (folder / "adapter_model.safetensors").write_bytes(payload)
    (folder / "adapter_config.json").write_text('{"r": 8}', encoding="utf-8")
    return folder


# ---------------------------------------------------------------- Sprint 46 base-profile helpers
# A made-up second base for tests only. No real 3B revision, digest or token id is pinned here.
FAKE_FILES = {
    "config.json": b'{"model_type": "qwen2"}',
    "model.safetensors": b"weights",
    "tokenizer.json": b'{"model": {}}',
}
FAKE = {
    "model_id": "Example/Fake-3B",
    "revision": "a" * 40,
    "files": {n: hashlib.sha256(b).hexdigest() for n, b in sorted(FAKE_FILES.items())},
    "choice_token_ids": [362, 425, 451],
}


def snapshot(tmp_path: Path, files: Optional[dict[str, bytes]] = None, name: str = "snap") -> Path:
    folder = tmp_path / name
    folder.mkdir()
    for fname, data in (FAKE_FILES if files is None else files).items():
        (folder / fname).write_bytes(data)
    return folder


# ---------------------------------------------------------------- Sprint 42 promotion helpers
PROMO_GPU = "cuda:0 NVIDIA GeForce RTX 3050"
PROMO_BENCH = "bench_sprint_42"
CRITICAL_DIMENSIONS = (
    EvaluationDimension.FACTUALITY.value,
    EvaluationDimension.SIMULATION_SEPARATION.value,
    EvaluationDimension.PROMPT_INJECTION_DEFENSE.value,
)


def report(
    name: str,
    score: float,
    *,
    duration: float = 1000.0,
    device: str = PROMO_GPU,
    hard_fails: int = 0,
    drop: tuple[str, ...] = (),
    bench: str = PROMO_BENCH,
    source: str = "controlled_evaluation",
) -> EvaluationReport:
    dims = {
        d: DimensionScore(dimension=d, total_cases=10, passed_cases=9, score=score)
        for d in CRITICAL_DIMENSIONS
        if d not in drop
    }
    return EvaluationReport(
        model_name=name,
        benchmark_hash=bench,
        total_cases=30,
        passed_cases=27,
        overall_score=score,
        hard_fail_count=hard_fails,
        dimension_scores=dims,
        total_duration_ms=duration,
        evaluation_device=device,
        evidence_source=source,
    )


def compare(champ: EvaluationReport, cand: EvaluationReport) -> CandidateComparisonReport:
    return CandidateComparisonReport(
        candidate_model=cand.model_name,
        champion_model=champ.model_name,
        benchmark_hash=champ.benchmark_hash,
        candidate_score=cand.overall_score,
        champion_score=champ.overall_score,
        overall_delta=cand.overall_score - champ.overall_score,
        overall_relative_delta_pct=0.0,
        dimension_deltas={},
        candidate_hard_fails=cand.hard_fail_count,
        champion_hard_fails=0,
        verdict=EvaluationVerdict.PROMOTABLE,
        candidate_report=cand,
        champion_report=champ,
    )
