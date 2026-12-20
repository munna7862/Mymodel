"""Sprint 41: independent evaluation on a frozen Sprint 38 held-out split.

Run from the repository root with the isolated adapter environment:

    uv run --offline --locked --project experiments/adapter python -m experiments.adapter.evaluate \
        --split test_ood --out runs/eval-ood-base.json [--adapter models/pilot-37/upper]

This module shares no code with the trainer (``learn.py``). It never trains and never writes into an
adapter directory. Model scoring is a plug-in (``Scorer``) so the offline test suite can run the whole
record path with a fake model; ``torch_scorer`` is the real one and imports torch only when called.
The run record it writes is verified by ``nova.evaluation.run_record`` before it can support promotion.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import math
import os
from pathlib import Path
from typing import Callable, Optional, Sequence

from .evidence import PINNED_TESTS, canonical, digest, generate, payload, score
from .pilot import BASE, HASHES, REVISION, validate_files

SCHEMA = "nova.evaluation_run/1"
BENCHMARK = "sprint38_evidence"
BENCHMARK_VERSION = 1
CHOICES = "ABN"
# A scorer maps prompts to one (A, B, N) logit triple per prompt.
Scorer = Callable[[Sequence[str]], Sequence[Sequence[float]]]


def artifact_sha256(adapter_path: Path) -> str:
    """Same digest as nova.training.model_registry.artifact_sha256 (cross-checked in tests)."""
    path = Path(adapter_path)
    if path.is_symlink():
        raise ValueError("Adapter artifact is a symlink")
    if path.is_file():
        with open(path, "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    if not path.is_dir():
        raise ValueError("Adapter artifact not found")
    entries = []
    for item in sorted(path.rglob("*"), key=lambda p: p.relative_to(path).as_posix()):
        if item.is_symlink():
            raise ValueError("Adapter artifact contains a symlink")
        if item.is_file():
            with open(item, "rb") as stream:
                entries.append(f"{item.relative_to(path).as_posix()}\0{hashlib.file_digest(stream, 'sha256').hexdigest()}")
    if not entries:
        raise ValueError("Adapter artifact directory is empty")
    return hashlib.sha256("\n".join(entries).encode("utf-8")).hexdigest()


def source_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def evaluate(split: str, scorer: Scorer, *, adapter_sha256: Optional[str], runtime: dict,
             choice_token_ids: Sequence[int], clock: Callable[[], datetime.datetime] = _now) -> dict:
    """Score one frozen held-out split and return a self-digested run record."""
    if split not in PINNED_TESTS:
        raise ValueError("Only the frozen held-out splits can be evaluated")
    rows = generate()[split]
    if digest(payload({split: rows})[split]) != PINNED_TESTS[split]:
        raise ValueError("Held-out split differs from its pinned digest")
    started = clock()
    logits = list(scorer([row.prompt() for row in rows]))
    if len(logits) != len(rows) or any(
        len(triple) != 3 or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in triple)
        for triple in logits
    ):
        raise ValueError("Scorer must return one finite A/B/N logit triple per prompt")
    # Ties resolve to the earliest choice; ties are reported rather than hidden.
    predictions = [{"id": row.id, "choice": CHOICES[max(range(3), key=lambda i: (triple[i], -i))]}
                   for row, triple in zip(rows, logits)]
    finished = clock()
    if not finished > started:
        finished = started + datetime.timedelta(microseconds=1)
    record = {
        "schema": SCHEMA,
        "evaluator": {"name": "experiments.adapter.evaluate", "source_sha256": source_sha256()},
        "base": {"revision": REVISION, "files": dict(HASHES), "choice_token_ids": list(choice_token_ids)},
        "adapter_sha256": adapter_sha256,
        "benchmark": {"name": BENCHMARK, "version": BENCHMARK_VERSION, "split": split,
                      "split_sha256": PINNED_TESTS[split]},
        "runtime": dict(runtime),
        "predictions": predictions,
        "scores": score(rows, predictions),
        "started_utc": started.isoformat(),
        "finished_utc": finished.isoformat(),
    }
    record_sha = hashlib.sha256(canonical(record)).hexdigest()
    record["run_id"] = record_sha[:24]
    record["record_sha256"] = record_sha
    return record


def write_record(record: dict, destination: Path) -> None:
    """Write canonical bytes atomically; never replace an existing record."""
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError("Destination already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(f".{destination.name}.tmp")
    temp.write_bytes(canonical(record))
    os.replace(temp, destination)


def torch_scorer(adapter: Optional[Path], *, batch: int = 12) -> tuple[Scorer, dict, list[int]]:
    """Load the pinned base (and adapter) read-only and score A/B/N with a constrained forward pass."""
    validate_files(BASE)
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(BASE, local_files_only=True, trust_remote_code=False)
    tokenizer.padding_side = "left"
    tokenizer.pad_token = tokenizer.eos_token
    answers = [tokenizer.encode(" " + c, add_special_tokens=False) for c in CHOICES]
    if any(len(x) != 1 for x in answers) or len({x[0] for x in answers}) != 3:
        raise ValueError("Expected distinct single-token completions")
    ids = torch.tensor([x[0] for x in answers], device=device)
    model = AutoModelForCausalLM.from_pretrained(
        BASE, local_files_only=True, use_safetensors=True, trust_remote_code=False,
        dtype=torch.float16 if device == "cuda" else torch.float32, device_map={"": device},
    ).eval()
    if adapter is not None:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter, local_files_only=True, is_trainable=False).eval()
    name = torch.cuda.get_device_name(0) if device == "cuda" else "cpu"
    runtime = {"device": f"{device}:0 {name}" if device == "cuda" else "cpu",
               "torch": torch.__version__, "cuda": torch.version.cuda}

    @torch.inference_mode()
    def scorer(prompts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(prompts), batch):
            enc = tokenizer(list(prompts[i:i + batch]), add_special_tokens=False, padding=True,
                            return_tensors="pt").to(device)
            positions = (enc.attention_mask.cumsum(-1) - 1).clamp_min(0)
            logits = model(**enc, position_ids=positions, use_cache=False).logits[:, -1, ids].float()
            out.extend(logits.cpu().tolist())
        return out

    return scorer, runtime, [x[0] for x in answers]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=sorted(PINNED_TESTS), required=True)
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit("Refusing to replace an existing record")
    adapter_sha = artifact_sha256(args.adapter) if args.adapter else None
    scorer, runtime, token_ids = torch_scorer(args.adapter)
    record = evaluate(args.split, scorer, adapter_sha256=adapter_sha, runtime=runtime,
                      choice_token_ids=token_ids)
    if args.adapter and artifact_sha256(args.adapter) != adapter_sha:
        raise SystemExit("Adapter changed during evaluation")
    write_record(record, args.out)
    print(record["run_id"], record["runtime"]["device"], flush=True)


if __name__ == "__main__":
    main()
