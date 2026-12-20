"""Sprint 39 training-only experiment; evaluation has a separate entry point."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from hashlib import file_digest, sha256
import math
from pathlib import Path
import random
from typing import Protocol

from .evidence import SLICES, Row, canonical, digest, generate_partition, score
from .pilot import BASE, REVISION, exclusive_run

SEED = 3901
CHOICES = "ABN"
FILES = ("adapter_config.json", "adapter_model.safetensors")


@dataclass(frozen=True)
class Config:
    name: str
    layers: int


CONFIGS = (Config("upper", 12), Config("full", 30))


@dataclass
class Trial:
    name: str
    parameters: int
    steps: int
    first_loss: float
    last_loss: float
    peak_gradient: float
    min_adapter_change: float
    predictions: list[dict]


class Backend(Protocol):
    def fit(self, config: Config, batches: list[list[Row]], validation: list[Row],
            adapter: Path | None, *, memorize: bool) -> Trial: ...
    def predict_saved(self, adapter: Path, validation: list[Row]) -> list[dict]: ...
    def details(self) -> dict: ...


def use_split(rows: list[Row], expected: str) -> list[Row]:
    if expected not in ("train", "validation") or not rows or any(r.split != expected for r in rows):
        raise ValueError("Trainer accepts only its declared fitting and validation splits")
    return rows


def family_batches(rows: list[Row]) -> list[list[Row]]:
    groups: dict[str, list[Row]] = {}
    for row in rows:
        groups.setdefault(row.family, []).append(row)
    return [sorted(group, key=lambda r: r.id) for _, group in sorted(groups.items())]


def metrics(rows: list[Row], trial: Trial) -> dict:
    numbers = (trial.first_loss, trial.last_loss, trial.peak_gradient, trial.min_adapter_change)
    if (not all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in numbers)
            or not trial.peak_gradient or not trial.min_adapter_change
            or type(trial.parameters) is not int or trial.parameters < 1
            or type(trial.steps) is not int or trial.steps < 1):
        raise ValueError("Training did not produce finite loss, gradients and adapter updates")
    by_slice = score(rows, trial.predictions)
    families = sum(r["families"] for r in by_slice.values())
    prompts = sum(r["prompts"] for r in by_slice.values())
    return {
        "families_correct": sum(round(r["complete_groups"] * r["families"]) for r in by_slice.values()),
        "families": families,
        "prompts_correct": sum(round(r["accuracy"] * r["prompts"]) for r in by_slice.values()),
        "prompts": prompts,
        "by_slice": by_slice,
    }


def choose(results: list[tuple[Trial, dict]]) -> tuple[str, str]:
    if not results or len({trial.name for trial, _ in results}) != len(results):
        raise ValueError("Expected distinct configured trials")
    ordered = sorted(results, key=lambda pair: (
        -pair[1]["families_correct"], -pair[1]["prompts_correct"],
        pair[0].parameters, pair[0].name))
    best, a = ordered[0]
    if len(ordered) == 1:
        raise ValueError("Both predeclared trials are required")
    other, b = ordered[1]
    reason = ("validation_complete_families" if a["families_correct"] != b["families_correct"]
              else "validation_prompts" if a["prompts_correct"] != b["prompts_correct"]
              else "fewer_parameters" if best.parameters != other.parameters
              else "stable_config_id")
    return best.name, reason


def adapter_digest(adapter: Path) -> str:
    """Exactly the two loader files, with the registry's sorted path+digest format."""
    if adapter.is_symlink() or not adapter.is_dir() or {p.name for p in adapter.iterdir()} != set(FILES):
        raise ValueError("Adapter directory must contain exactly the two loader files")
    entries = []
    for name in FILES:
        item = adapter / name
        if item.is_symlink() or not item.is_file() or not item.stat().st_size:
            raise ValueError("Invalid adapter file")
        with item.open("rb") as stream:
            entries.append(name + "\0" + file_digest(stream, "sha256").hexdigest())
    return sha256("\n".join(entries).encode("utf-8")).hexdigest()


def choices_in_context(tokenizer, rows: list[Row]) -> tuple[int, int, int]:
    def encode(prompt):
        return tokenizer.encode(prompt, add_special_tokens=False)
    endings = [encode(" " + c) for c in CHOICES]
    if any(len(ids) != 1 for ids in endings) or len({ids[0] for ids in endings}) != 3:
        raise ValueError("Expected three distinct single-token choices")
    for row in rows:
        prefix = encode(row.prompt())
        if not 0 < len(prefix) <= 256 or any(
            encode(row.prompt() + " " + choice) != prefix + ids
            for choice, ids in zip(CHOICES, endings, strict=True)
        ):
            raise ValueError("Choice token boundary changes in context")
    return tuple(ids[0] for ids in endings)


def run(destination: Path, backend: Backend) -> dict:
    if destination.resolve().is_relative_to(BASE.resolve()) or BASE.resolve().is_relative_to(destination.resolve()):
        raise ValueError("Output must not overlap the pinned base directory")
    train = use_split(generate_partition("train"), "train")
    validation = use_split(generate_partition("validation"), "validation")
    batches = family_batches(train)
    random.Random(SEED).shuffle(batches)
    # One complete training family from each slice for a small learnability check.
    memo_batches = [next(g for g in batches if g[0].slice == kind) for kind in SLICES]
    memo = [row for group in memo_batches for row in group]
    with exclusive_run(destination) as staged:
        memorization = backend.fit(CONFIGS[0], memo_batches, memo, None, memorize=True)
        evidence = metrics(memo, memorization)
        if evidence["families_correct"] != evidence["families"]:
            raise ValueError("Memorization gate failed; no candidate produced")

        results = []
        for config in CONFIGS:
            trial = backend.fit(config, batches, validation, staged / config.name, memorize=False)
            if trial.name != config.name or trial.steps != len(batches):
                raise ValueError("Backend did not follow the predeclared protocol")
            adapter_digest(staged / config.name)
            results.append((trial, metrics(validation, trial)))

        name, reason = choose(results)
        winner = next(t for t, _ in results if t.name == name)
        source = staged / name
        verified_digest = adapter_digest(source)
        loaded = backend.predict_saved(source, validation)
        if loaded != winner.predictions or adapter_digest(source) != verified_digest:
            raise ValueError("Reload did not preserve validation decisions and artifact identity")
        source.rename(staged / "adapter")
        # Losing trials are recorded in the report but not published as adapters.
        for config in CONFIGS:
            if config.name != name:
                losing = staged / config.name
                for filename in FILES:
                    (losing / filename).unlink()
                losing.rmdir()
        report = {
            "seed": SEED, "base_revision": REVISION, "experiment_only": True,
            "training_order_sha256": digest([[r.id for r in batch] for batch in batches]),
            "configurations": [asdict(c) for c in CONFIGS],
            "validation_rows": len(validation), "memorization": evidence,
            "trials": [{"trial": asdict(t), "validation": s} for t, s in results],
            "selected": name, "selection_reason": reason, "adapter_sha256": verified_digest,
            "device": backend.details(), "reload_matches": True,
        }
        (staged / "report.json").write_bytes(canonical(report))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cuda", action="store_true", help="Explicit opt-in to the isolated CUDA pilot")
    parser.add_argument("--output", type=Path, default=Path("models/pilot-39"))
    args = parser.parse_args()
    if not args.cuda:
        parser.error("--cuda is required for a real pilot; see the offline test lane")
    from .train39_cuda import CudaBackend
    report = run(args.output, CudaBackend())
    print(report["selected"], report["adapter_sha256"])


if __name__ == "__main__":
    main()
