"""Sprint 53: balanced 3B QLoRA training schedule, full-validation evaluation, and regression gates.

Pure Python with zero ML imports on import or ``plan``/``compare``. Held-out ``test_iid`` and
``test_ood`` splits are never read here. No candidate is promoted or activated automatically.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import random
from typing import Any, Optional, Sequence

from .evidence import SLICES, Row, digest, generate_partition, score
from .train39 import family_batches, use_split
from .train40 import Refused, json_file, verify_snapshot

ALLOWED_STEPS: tuple[int, ...] = (24, 48, 96, 128)
DEFAULT_STEPS = 48
DEFAULT_LR = 1e-4
MIN_LR = 1e-5
MAX_LR = 5e-4
DEFAULT_SEED = 5301
RELOAD_PER_SLICE = 8
EXPECTED_VALIDATION_PROMPTS = 384
CHOICES = ("A", "B", "N")

# Shared contract verified against experiments.adapter.nf4._check_adapter.
LORA_CONFIG: dict[str, Any] = {
    "task_type": "CAUSAL_LM",
    "r": 8,
    "lora_alpha": 16,
    "target_modules": ["q_proj", "v_proj"],
    "lora_dropout": 0,
}


@dataclass(frozen=True)
class RegressionPolicy:
    """Validation-only gates preventing per-slice collapse and label bias."""

    min_overall_gain: float = 0.05
    max_slice_drop: float = 0.10
    min_slice_accuracy: float = 0.50
    max_ab_skew: float = 0.25
    max_choice_share: float = 0.55
    min_both_orders: float = 0.50


def validate_hyperparameters(steps: int, lr: float) -> None:
    if type(steps) is not int or steps not in ALLOWED_STEPS:
        raise Refused("invalid_steps")
    if isinstance(lr, bool) or not isinstance(lr, (int, float)) or not math.isfinite(lr) or not (MIN_LR <= lr <= MAX_LR):
        raise Refused("invalid_learning_rate")


def lr_multiplier(step: int, total_steps: int) -> float:
    """Linear warmup (0.1 -> 1.0) followed by cosine decay (1.0 -> 0.1)."""
    if type(total_steps) is not int or total_steps < 2:
        raise Refused("invalid_steps")
    if type(step) is not int or step < 0:
        raise Refused("invalid_step_index")
    if step >= total_steps - 1:
        return 0.1
    warmup = max(2, total_steps // 10)
    if step < warmup:
        return 0.1 + 0.9 * (step / warmup)
    progress = (step - warmup) / max(1, (total_steps - 1) - warmup)
    return 0.1 + 0.45 * (1.0 + math.cos(math.pi * progress))


def balanced_family_schedule(
    rows: Sequence[Row],
    steps: int = DEFAULT_STEPS,
    seed: int = DEFAULT_SEED,
) -> list[list[Row]]:
    """Build 4-family cycles (one family per slice) with exact 1:1:1 A:B:N balance."""
    validate_hyperparameters(steps, DEFAULT_LR)
    checked = use_split(list(rows), "train")
    per_slice = steps // len(SLICES)
    rng = random.Random(seed)

    by_slice: dict[str, list[list[Row]]] = {}
    for kind in SLICES:
        families = family_batches([row for row in checked if row.slice == kind])
        if len(families) < per_slice:
            raise Refused("insufficient_slice_families")
        shuffled = list(families)
        rng.shuffle(shuffled)
        by_slice[kind] = shuffled[:per_slice]

    schedule: list[list[Row]] = []
    for cycle in range(per_slice):
        order = list(SLICES)
        rng.shuffle(order)
        for kind in order:
            schedule.append(by_slice[kind][cycle])

    summary = schedule_summary(schedule)
    counts = summary["choice_counts"]
    if counts["A"] != counts["B"] or counts["B"] != counts["N"]:
        raise Refused("unbalanced_training_schedule")
    if not summary["all_families_paired"]:
        raise Refused("unpaired_family_batch")
    return schedule


def schedule_summary(batches: Sequence[Sequence[Row]]) -> dict[str, Any]:
    """Summarize slice balance, label counts, pairing integrity, and digest."""
    slice_steps: Counter[str] = Counter()
    slice_rows: Counter[str] = Counter()
    choice_counts: Counter[str] = Counter()
    all_paired = True

    for batch in batches:
        if len(batch) < 2:
            all_paired = False
        kinds = {row.slice for row in batch}
        if len(kinds) != 1:
            raise Refused("mixed_slice_batch")
        kind = next(iter(kinds))
        slice_steps[kind] += 1
        slice_rows[kind] += len(batch)
        local_choices = Counter(row.choice for row in batch)
        choice_counts.update(local_choices)
        if kind in ("property_switch", "prefix_distractor"):
            if local_choices["A"] == 0 or local_choices["A"] != local_choices["B"] or local_choices["N"] != 0:
                all_paired = False
        elif local_choices["N"] != len(batch):
            all_paired = False

    return {
        "steps": len(batches),
        "rows": sum(len(batch) for batch in batches),
        "slice_steps": {kind: slice_steps[kind] for kind in SLICES},
        "slice_rows": {kind: slice_rows[kind] for kind in SLICES},
        "choice_counts": {choice: choice_counts[choice] for choice in CHOICES},
        "all_families_paired": all_paired,
        "schedule_sha256": digest([[row.id for row in batch] for batch in batches]),
    }


def stratified_validation_subset(
    rows: Sequence[Row],
    per_slice: int = RELOAD_PER_SLICE,
) -> list[Row]:
    """Select a deterministic, slice-balanced validation subset for adapter reload verification."""
    if type(per_slice) is not int or per_slice < 1:
        raise Refused("invalid_reload_subset_size")
    checked = use_split(list(rows), "validation")
    subset: list[Row] = []
    for kind in SLICES:
        members = sorted((row for row in checked if row.slice == kind), key=lambda row: row.id)
        if len(members) < per_slice:
            raise Refused("insufficient_validation_slice_rows")
        subset.extend(members[:per_slice])
    return subset


def evaluate_validation(rows: Sequence[Row], predictions: Sequence[dict[str, str]]) -> dict[str, Any]:
    """Score predictions on the complete 384-row validation split only."""
    checked = use_split(list(rows), "validation")
    expected_ids = {row.id for row in generate_partition("validation")}
    if len(checked) != EXPECTED_VALIDATION_PROMPTS or {row.id for row in checked} != expected_ids:
        raise Refused("incomplete_validation_split")

    pred_list = list(predictions)
    by_slice = score(checked, pred_list)
    counts = Counter(item["choice"] for item in pred_list)
    if any(choice not in CHOICES for choice in counts):
        raise Refused("invalid_prediction_choice")

    choice_counts = {choice: counts[choice] for choice in CHOICES}
    prompts = sum(entry["prompts"] for entry in by_slice.values())
    prompts_correct = sum(round(entry["accuracy"] * entry["prompts"]) for entry in by_slice.values())
    families = sum(entry["families"] for entry in by_slice.values())
    families_correct = sum(round(entry["complete_groups"] * entry["families"]) for entry in by_slice.values())
    pair_weighted = sum(
        entry["both_orders"] * (entry["prompts"] / 2) for entry in by_slice.values()
    )
    total_pairs = sum(entry["prompts"] / 2 for entry in by_slice.values())
    ab_total = choice_counts["A"] + choice_counts["B"]
    overall = {
        "prompts": prompts,
        "prompts_correct": prompts_correct,
        "accuracy": prompts_correct / prompts,
        "families": families,
        "families_correct": families_correct,
        "complete_groups": families_correct / families,
        "both_orders": pair_weighted / total_pairs,
        "min_slice_accuracy": min(by_slice[kind]["accuracy"] for kind in SLICES),
        "choice_counts": choice_counts,
        "ab_skew": abs(choice_counts["A"] - choice_counts["B"]) / max(1, ab_total),
        "max_choice_share": max(choice_counts.values()) / prompts,
    }
    return {"overall": overall, "by_slice": by_slice}


def check_regression_gate(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    policy: RegressionPolicy = RegressionPolicy(),
) -> dict[str, Any]:
    """Evaluate a candidate's full-validation metrics against the baseline and regression policy."""
    base_overall = baseline["overall"]
    cand_overall = candidate["overall"]
    base_slices = baseline["by_slice"]
    cand_slices = candidate["by_slice"]

    overall_gain = cand_overall["accuracy"] - base_overall["accuracy"]
    slice_deltas = {
        kind: cand_slices[kind]["accuracy"] - base_slices[kind]["accuracy"] for kind in SLICES
    }
    failures: list[str] = []

    if overall_gain < policy.min_overall_gain:
        failures.append(f"overall_gain:{overall_gain:.4f}<{policy.min_overall_gain:.4f}")
    for kind in SLICES:
        delta = slice_deltas[kind]
        if delta < -policy.max_slice_drop:
            failures.append(f"slice_drop:{kind}:{delta:.4f}<-{policy.max_slice_drop:.4f}")
        acc = cand_slices[kind]["accuracy"]
        if acc < policy.min_slice_accuracy:
            failures.append(f"slice_floor:{kind}:{acc:.4f}<{policy.min_slice_accuracy:.4f}")
    if cand_overall["ab_skew"] > policy.max_ab_skew:
        failures.append(f"ab_skew:{cand_overall['ab_skew']:.4f}>{policy.max_ab_skew:.4f}")
    if cand_overall["max_choice_share"] > policy.max_choice_share:
        failures.append(f"max_choice_share:{cand_overall['max_choice_share']:.4f}>{policy.max_choice_share:.4f}")
    if cand_overall["both_orders"] < policy.min_both_orders:
        failures.append(f"both_orders:{cand_overall['both_orders']:.4f}<{policy.min_both_orders:.4f}")

    return {
        "passed": not failures,
        "failures": failures,
        "overall_gain": overall_gain,
        "slice_deltas": slice_deltas,
        "policy": asdict(policy),
    }


def _extract_label(report: dict[str, Any], index: int) -> str:
    label = report.get("run_label")
    if isinstance(label, str) and label.strip():
        return label.strip()
    steps = report.get("steps", "?")
    lr = report.get("learning_rate", "?")
    seed = report.get("seed", index)
    return f"s{steps}-lr{lr}-seed{seed}"


def _loss_summary(report: dict[str, Any]) -> dict[str, Any]:
    curve = report.get("learning_curve")
    if isinstance(curve, list) and curve:
        losses = [float(item["loss"]) for item in curve if isinstance(item, dict) and "loss" in item]
        skipped = sum(1 for item in curve if isinstance(item, dict) and item.get("skipped"))
        if losses:
            return {
                "first": losses[0],
                "last": losses[-1],
                "min": min(losses),
                "mean": sum(losses) / len(losses),
                "skipped_steps": skipped,
            }
    return {
        "first": report.get("training_loss_first"),
        "last": report.get("training_loss_last"),
        "min": None,
        "mean": None,
        "skipped_steps": report.get("skipped_overflow_steps", 0),
    }


def compare_candidates(
    reports: Sequence[dict[str, Any]],
    policy: RegressionPolicy = RegressionPolicy(),
) -> dict[str, Any]:
    """Rank candidate reports strictly on full-validation metrics and regression gates."""
    if not reports:
        raise Refused("no_candidate_reports")

    reference_snapshot: Optional[dict[str, Any]] = None
    reference_baseline: Optional[dict[str, Any]] = None
    quantizations: list[Optional[str]] = []
    ranked: list[dict[str, Any]] = []

    for index, report in enumerate(reports):
        if not isinstance(report, dict) or "validation" not in report or "baseline_validation" not in report:
            raise Refused("malformed_candidate_report")
        snapshot = report.get("snapshot")
        if not isinstance(snapshot, dict) or not {"model_id", "revision", "files"}.issubset(snapshot):
            raise Refused("missing_snapshot_identity")
        quant = report.get("quantization")
        if quant is not None and (not isinstance(quant, str) or not quant.strip() or quant != quant.strip()):
            raise Refused("invalid_quantization")
        quantizations.append(quant)
        if reference_snapshot is None:
            reference_snapshot = snapshot
            reference_baseline = report["baseline_validation"]
        elif snapshot != reference_snapshot:
            raise Refused("snapshot_identity_mismatch")

        baseline = report["baseline_validation"]
        candidate = report["validation"]
        gate = check_regression_gate(baseline, candidate, policy=policy)
        ranked.append({
            "run_label": _extract_label(report, index),
            "steps": report.get("steps", 0),
            "learning_rate": report.get("learning_rate"),
            "seed": report.get("seed"),
            "adapter_sha256": report.get("adapter_sha256"),
            "gate": gate,
            "validation": candidate,
            "loss": _loss_summary(report),
            "peak_cuda_reserved_mib": report.get("peak_cuda_reserved_mib"),
        })

    present_quants = {q for q in quantizations if q is not None}
    if present_quants and (len(present_quants) > 1 or None in quantizations):
        raise Refused("quantization_mismatch")

    ranked.sort(
        key=lambda item: (
            not item["gate"]["passed"],
            -item["validation"]["overall"]["complete_groups"],
            -item["validation"]["overall"]["accuracy"],
            -item["validation"]["overall"]["min_slice_accuracy"],
            item["validation"]["overall"]["ab_skew"],
            item["steps"],
            item["run_label"],
        )
    )
    top = ranked[0]
    recommended = top["run_label"] if top["gate"]["passed"] else None
    return {
        "schema": "nova.sprint53_comparison/1",
        "snapshot": {
            "model_id": reference_snapshot["model_id"],
            "revision": reference_snapshot["revision"],
        },
        "quantization": next(iter(present_quants), None),
        "policy": asdict(policy),
        "baseline_validation": reference_baseline,
        "candidates": ranked,
        "recommended_candidate": recommended,
        "promotion_allowed": False,
        "heldout_used": False,
    }


def _pct(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value * 100:.2f}%"


def _fmt(value: Optional[float], digits: int = 4) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def render_comparison_markdown(comparison: dict[str, Any]) -> str:
    """Render a path-free Markdown comparison report with tables and next steps."""
    snap = comparison["snapshot"]
    baseline = comparison["baseline_validation"]
    base_overall = baseline["overall"]
    candidates = comparison["candidates"]
    recommended = comparison["recommended_candidate"]

    lines = [
        "# Sprint 53 Validation Comparison",
        "",
        f"- **Model:** `{snap['model_id']}` (`{snap['revision']}`)",
        *(
            [f"- **Quantization:** `{comparison['quantization']}`"]
            if comparison.get("quantization")
            else []
        ),
        f"- **Recommended candidate:** `{recommended}`" if recommended else "- **Recommended candidate:** `none` (no candidate passed all gates)",
        "- **Held-out splits used:** `False` (selection used full 384-row `validation` only)",
        "- **Promotion allowed:** `False` (manual held-out evaluation and review required)",
        "",
        "## Candidate Ranking",
        "",
        "| Rank | Run | Steps | LR | Gate | Accuracy | Complete Groups | Both Orders | Min Slice | A/B Skew | Loss (First → Last) | Peak VRAM (MiB) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for rank, item in enumerate(candidates, 1):
        ov = item["validation"]["overall"]
        loss = item["loss"]
        status = "PASS" if item["gate"]["passed"] else "FAIL"
        vram = "n/a" if item["peak_cuda_reserved_mib"] is None else str(item["peak_cuda_reserved_mib"])
        lr_text = "n/a" if item["learning_rate"] is None else f"{item['learning_rate']:.2e}"
        lines.append(
            f"| {rank} | `{item['run_label']}` | {item['steps']} | {lr_text} | {status} | "
            f"{_pct(ov['accuracy'])} | {_pct(ov['complete_groups'])} | {_pct(ov['both_orders'])} | "
            f"{_pct(ov['min_slice_accuracy'])} | {_fmt(ov['ab_skew'], 3)} | "
            f"{_fmt(loss['first'])} → {_fmt(loss['last'])} | {vram} |"
        )

    lines.extend([
        "",
        "## Per-Slice Validation Accuracy",
        "",
        "| Run | " + " | ".join(SLICES) + " | Overall |",
        "| --- | " + " | ".join(["---"] * (len(SLICES) + 1)) + " |",
        "| `baseline` | "
        + " | ".join(_pct(baseline["by_slice"][kind]["accuracy"]) for kind in SLICES)
        + f" | {_pct(base_overall['accuracy'])} |",
    ])
    for item in candidates:
        slices = item["validation"]["by_slice"]
        ov = item["validation"]["overall"]
        cells = []
        for kind in SLICES:
            delta_pp = item["gate"]["slice_deltas"][kind] * 100
            cells.append(f"{_pct(slices[kind]['accuracy'])} ({delta_pp:+.2f} pp)")
        lines.append(f"| `{item['run_label']}` | " + " | ".join(cells) + f" | {_pct(ov['accuracy'])} |")

    lines.extend([
        "",
        "## Prediction Bias (A / B / N Counts)",
        "",
        "| Run | A | B | N | A/B Skew | Max Choice Share |",
        "| --- | --- | --- | --- | --- | --- |",
        f"| `baseline` | {base_overall['choice_counts']['A']} | {base_overall['choice_counts']['B']} | "
        f"{base_overall['choice_counts']['N']} | {_fmt(base_overall['ab_skew'], 3)} | "
        f"{_pct(base_overall['max_choice_share'])} |",
    ])
    for item in candidates:
        ov = item["validation"]["overall"]
        cc = ov["choice_counts"]
        lines.append(
            f"| `{item['run_label']}` | {cc['A']} | {cc['B']} | {cc['N']} | "
            f"{_fmt(ov['ab_skew'], 3)} | {_pct(ov['max_choice_share'])} |"
        )

    failed = [item for item in candidates if not item["gate"]["passed"]]
    if failed:
        lines.extend(["", "## Gate Failures", ""])
        for item in failed:
            lines.append(f"- `{item['run_label']}`: " + ", ".join(item["gate"]["failures"]))

    lines.extend([
        "",
        "## Next Step",
        "",
    ])
    if recommended:
        lines.append(
            f"Evaluate only `{recommended}` against the frozen held-out splits using "
            "`python -m experiments.adapter.evaluate --base-profile qwen2.5-3b --nf4 --split test_ood ...` "
            "(and `test_iid`). Keep the adapter inactive until review."
        )
    else:
        lines.append(
            "Do not run held-out evaluation or promote any candidate. Adjust learning rate, step budget, "
            "or target modules and re-compare on `validation`."
        )
    lines.append("")
    return "\n".join(lines)


def _write_exclusive_text(path: Path, content: str) -> None:
    if path.is_symlink() or not path.name or path.name.endswith((" ", ".")) or ":" in path.name:
        raise Refused("invalid_output")
    try:
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
    except FileExistsError:
        raise Refused("output_already_exists") from None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="Inspect the balanced family schedule without ML imports")
    plan.add_argument("--steps", type=int, default=DEFAULT_STEPS)
    plan.add_argument("--lr", type=float, default=DEFAULT_LR)
    plan.add_argument("--seed", type=int, default=DEFAULT_SEED)

    compare = sub.add_parser("compare", help="Compare Sprint 53 validation reports")
    compare.add_argument("--reports", type=Path, nargs="+", required=True)
    compare.add_argument("--out-md", type=Path)

    run = sub.add_parser("run", help="Run a guarded balanced 3B QLoRA training trial")
    run.add_argument("--snapshot", type=Path, required=True)
    run.add_argument("--manifest", type=Path, required=True)
    run.add_argument("--model-id", required=True)
    run.add_argument("--revision", required=True)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--steps", type=int, default=DEFAULT_STEPS)
    run.add_argument("--lr", type=float, default=DEFAULT_LR)
    run.add_argument("--seed", type=int, default=DEFAULT_SEED)
    run.add_argument("--baseline-validation", type=Path)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            validate_hyperparameters(args.steps, args.lr)
            batches = balanced_family_schedule(generate_partition("train"), steps=args.steps, seed=args.seed)
            summary = schedule_summary(batches)
            payload = {
                "status": "planned",
                "seed": args.seed,
                "learning_rate": args.lr,
                "lr_start": args.lr * lr_multiplier(0, args.steps),
                "lr_peak": args.lr * max(lr_multiplier(s, args.steps) for s in range(args.steps)),
                "lr_end": args.lr * lr_multiplier(args.steps - 1, args.steps),
                "lora_config": LORA_CONFIG,
                "heldout_used": False,
                "promotion_allowed": False,
                **summary,
            }
            print(json.dumps(payload, sort_keys=True))
            return 0

        if args.command == "compare":
            loaded = [json_file(path) for path in args.reports]
            comparison = compare_candidates(loaded)
            if args.out_md is not None:
                _write_exclusive_text(args.out_md, render_comparison_markdown(comparison))
            print(json.dumps(comparison, sort_keys=True))
            return 0

        validate_hyperparameters(args.steps, args.lr)
        snapshot, verified = verify_snapshot(args.snapshot, args.manifest, args.model_id, args.revision)
        from .train53_cuda import run_balanced_trial

        report = run_balanced_trial(
            snapshot,
            args.manifest,
            verified,
            args.output,
            steps=args.steps,
            learning_rate=args.lr,
            seed=args.seed,
            baseline_validation_path=args.baseline_validation,
        )
        print(json.dumps(report, sort_keys=True))
        return 0
    except Refused as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}))
        return 2
    except (OSError, RuntimeError, RecursionError, TypeError, ValueError):
        print(json.dumps({"status": "blocked", "reason": "local_operation_failed"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
