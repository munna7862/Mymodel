"""Sprint 41: independent evaluation on a frozen Sprint 38 held-out split.

Run from the repository root with the isolated adapter environment:

    uv run --offline --locked --project experiments/adapter python -m experiments.adapter.evaluate \
        --split test_ood --out runs/eval-ood-base.json [--adapter models/pilot-37/upper]

Sprint 46: ``--base-profile NAME --snapshot DIR`` evaluates against another approved base, and
``--propose-profile`` prints a profile entry for a verified snapshot (see docs/testing/qa_review_sprint_46.md).

This module shares no code with the trainer (``learn.py``). It never trains and never writes into an
adapter directory. Model scoring is a plug-in (``Scorer``) so the offline test suite can run the whole
record path with a fake model; ``torch_scorer`` is the real one and imports torch only when called.
The run record it writes is verified by ``nova.evaluation.run_record`` before it can support promotion.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Callable, Optional, Sequence

from .evidence import PINNED_TESTS, canonical, digest, generate, payload, score
from .pilot import BASE, HASHES, REVISION, validate_files

SCHEMA = "nova.evaluation_run/1"
BENCHMARK = "sprint38_evidence"
BENCHMARK_VERSION = 1
CHOICES = "ABN"
FILES = ("adapter_config.json", "adapter_model.safetensors")
# Must equal nova.evaluation.run_record.PINNED_PROMPTS (cross-checked in tests).
PINNED_PROMPTS = {
    "test_iid": "af4b94617e12ce10552675026bcba8da83c11f6ae11beaeba63fc5929f3c8eb3",
    "test_ood": "07a71c0c04859cf7d058eee84662c2996b3e7a22f155cb4fbac8ffd9b0f19a3f",
}
# Sprint 46: approved base profiles. Must equal nova.evaluation.run_record.APPROVED_BASES (cross-checked
# in tests). The default 135M path still writes the Sprint 41 base form so its records are unchanged.
DEFAULT_PROFILE = "smollm2-135m"
APPROVED_BASES = {
    DEFAULT_PROFILE: {"model_id": "HuggingFaceTB/SmolLM2-135M-Instruct", "revision": REVISION,
                      "files": dict(HASHES), "choice_token_ids": [330, 389, 442]},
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
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}/[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
REVISION_ID = re.compile(r"[0-9a-f]{40}")
PROFILE_NAME = re.compile(r"[a-z0-9][a-z0-9.-]{0,47}")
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


def require_adapter_shape(adapter: Path) -> None:
    """Sprint 39 contract: a directory holding exactly the two loader files; anything else fails closed."""
    path = Path(adapter)
    if path.is_symlink() or not path.is_dir() or sorted(p.name for p in path.iterdir()) != list(FILES):
        raise ValueError("Adapter must be a directory with exactly adapter_config.json and adapter_model.safetensors")


def _strict_target(path: Path) -> Path:
    """Canonical path for a file that may not exist yet: the deepest existing ancestor is resolved
    strictly (links and Windows short names), then the new parts are appended unchanged."""
    path = Path(path)
    if not path.is_absolute():
        path = Path.cwd() / path
    existing, rest = path, []
    while not existing.exists():
        if existing.name in ("", ".", ".."):
            raise ValueError("Record path must name a new file")
        rest.append(existing.name)
        existing = existing.parent
    return existing.resolve(strict=True).joinpath(*reversed(rest))


def check_output_location(destination: Path, inputs: Sequence[Path]) -> None:
    """Refuse to write a record inside (or above) a model input, before any inference runs."""
    if Path(destination).name in ("", ".", ".."):
        raise ValueError("Record path must name a new file")
    out = _strict_target(destination)
    for item in inputs:
        root = _strict_target(item)
        if out == root or out.is_relative_to(root):
            raise ValueError("Record path must be outside the base and adapter directories")


def prompts_sha256(rows) -> str:
    return hashlib.sha256(canonical([{"id": r.id, "prompt": r.prompt()} for r in rows])).hexdigest()


def check_choice_boundaries(encode: Callable[[str], list], prompts: Sequence[str]) -> list[int]:
    """Each choice must append exactly one expected token to every actual prompt, in context."""
    endings = [encode(" " + c) for c in CHOICES]
    if any(len(e) != 1 for e in endings) or len({e[0] for e in endings}) != 3:
        raise ValueError("Expected three distinct single-token choices")
    ids = [e[0] for e in endings]
    for prompt in prompts:
        prefix = encode(prompt)
        if not prefix or any(encode(prompt + " " + c) != prefix + [i] for c, i in zip(CHOICES, ids)):
            raise ValueError("Choice token boundary changes in context")
    return ids


def _file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_snapshot(folder: Path, files: dict) -> None:
    """The snapshot holds exactly the profile's files, as regular files with the pinned digests."""
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Base snapshot must be a real directory")
    if {p.name for p in folder.iterdir()} != set(files):
        raise ValueError("Base snapshot files differ from the profile")
    for name, expected in sorted(files.items()):
        item = folder / name
        if item.is_symlink() or not item.is_file():
            raise ValueError("Base snapshot files must be regular files")
        if _file_sha256(item) != expected:
            raise ValueError(f"Incorrect base file: {name}")


def profile_base(profile: str) -> dict:
    if profile not in APPROVED_BASES:
        raise ValueError("Unknown base profile")
    entry = APPROVED_BASES[profile]
    return {"profile": profile, "model_id": entry["model_id"], "revision": entry["revision"],
            "files": dict(entry["files"]), "choice_token_ids": list(entry["choice_token_ids"])}


def _tokenizer_choice_ids(snapshot: Path) -> list[int]:
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True, trust_remote_code=False)
    prompts = [row.prompt() for split in sorted(PINNED_TESTS) for row in generate()[split]]
    return check_choice_boundaries(lambda text: tokenizer.encode(text, add_special_tokens=False), prompts)


def propose_profile(name: str, snapshot: Path, manifest: Path, model_id: str, revision: str, *,
                    choice_ids: Optional[Callable[[Path], list]] = None) -> dict:
    """Check a local snapshot with the Sprint 40 gate and return an UNAPPROVED profile entry for review.

    ``train40.verify_snapshot`` runs first, before any tokenizer code: external manifest with exact
    identity, file set, sizes and digests; regular files; only known metadata and safetensors weights
    (no code or pickle files); a consistent shard index; no custom-code config; a Qwen2 tokenizer and
    architecture inside the 3B envelope.
    """
    from .train40 import verify_snapshot

    if not PROFILE_NAME.fullmatch(name) or not MODEL_ID.fullmatch(model_id) or not REVISION_ID.fullmatch(revision):
        raise ValueError("Invalid profile name, model id or revision")
    snapshot, verified = verify_snapshot(Path(snapshot), Path(manifest), model_id, revision)
    files = {file: entry["sha256"] for file, entry in sorted(verified["files"].items())}
    ids = [int(i) for i in (choice_ids or _tokenizer_choice_ids)(snapshot)]
    if len(ids) != 3 or len(set(ids)) != 3:
        raise ValueError("Expected three distinct single-token choices")
    validate_snapshot(snapshot, files)  # unchanged while the tokenizer read it
    return {name: {"model_id": model_id, "revision": revision, "files": files, "choice_token_ids": ids}}


def source_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def evaluate(split: str, scorer: Scorer, *, adapter_sha256: Optional[str], runtime: dict,
             choice_token_ids: Sequence[int], clock: Callable[[], datetime.datetime] = _now,
             profile: Optional[str] = None) -> dict:
    """Score one frozen held-out split and return a self-digested run record.

    With no ``profile`` the record carries the Sprint 41 base form for the 135M snapshot. With a profile
    it names the profile, and the scorer's choice ids must equal the profile's.
    """
    if profile is None:
        base = {"revision": REVISION, "files": dict(HASHES), "choice_token_ids": list(choice_token_ids)}
    elif profile == DEFAULT_PROFILE:
        raise ValueError("The 135M base is evaluated without --base-profile")
    else:
        base = profile_base(profile)
        if list(choice_token_ids) != base["choice_token_ids"]:
            raise ValueError("Choice token ids differ from the base profile")
    if split not in PINNED_TESTS:
        raise ValueError("Only the frozen held-out splits can be evaluated")
    rows = generate()[split]
    if digest(payload({split: rows})[split]) != PINNED_TESTS[split]:
        raise ValueError("Held-out split differs from its pinned digest")
    if prompts_sha256(rows) != PINNED_PROMPTS[split]:
        raise ValueError("Rendered prompts differ from their pinned digest")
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
        "base": base,
        "adapter_sha256": adapter_sha256,
        "benchmark": {"name": BENCHMARK, "version": BENCHMARK_VERSION, "split": split,
                      "split_sha256": PINNED_TESTS[split], "prompts_sha256": PINNED_PROMPTS[split]},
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
    """Publish canonical bytes without ever replacing an existing record, even under a race.

    Bytes go to a unique staging file, then ``os.link`` publishes it; linking fails if the target
    exists, so two writers can't clobber each other. The staging file is always removed.
    """
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".staging", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(canonical(record))
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(staging, destination)
        except FileExistsError:
            raise ValueError("Destination already exists")
    finally:
        Path(staging).unlink(missing_ok=True)


def torch_scorer(adapter: Optional[Path], *, batch: int = 12, base_dir: Path = BASE,
                 files: Optional[dict] = None) -> tuple[Scorer, dict, list[int]]:
    """Load the pinned base (and adapter) read-only and score A/B/N with a constrained forward pass.

    ``files`` names a profile's pinned files; the snapshot is checked against them before torch loads.
    """
    if files is None:
        validate_files(base_dir)
    else:
        validate_snapshot(base_dir, files)
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(base_dir, local_files_only=True, trust_remote_code=False)
    tokenizer.padding_side = "left"
    tokenizer.pad_token = tokenizer.eos_token
    answers = [tokenizer.encode(" " + c, add_special_tokens=False) for c in CHOICES]
    if any(len(x) != 1 for x in answers) or len({x[0] for x in answers}) != 3:
        raise ValueError("Expected distinct single-token completions")
    ids = torch.tensor([x[0] for x in answers], device=device)
    def encode(text: str) -> list:
        return tokenizer.encode(text, add_special_tokens=False)

    model = AutoModelForCausalLM.from_pretrained(
        base_dir, local_files_only=True, use_safetensors=True, trust_remote_code=False,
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
        if check_choice_boundaries(encode, prompts) != ids.tolist():
            raise ValueError("Choice tokens differ between isolated and in-context encoding")
        out: list[list[float]] = []
        for i in range(0, len(prompts), batch):
            enc = tokenizer(list(prompts[i:i + batch]), add_special_tokens=False, padding=True,
                            return_tensors="pt").to(device)
            positions = (enc.attention_mask.cumsum(-1) - 1).clamp_min(0)
            logits = model(**enc, position_ids=positions, use_cache=False).logits[:, -1, ids].float()
            out.extend(logits.cpu().tolist())
        return out

    return scorer, runtime, [x[0] for x in answers]


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=sorted(PINNED_TESTS))
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--nf4", action="store_true", help="guarded offline Qwen 3B evaluation on CUDA")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--base-profile", help="approved base profile; default is the 135M snapshot")
    parser.add_argument("--snapshot", type=Path, help="local snapshot for --base-profile or --propose-profile")
    parser.add_argument("--propose-profile", metavar="NAME",
                        help="print a profile entry for a verified snapshot and exit (writes nothing)")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--model-id")
    parser.add_argument("--revision")
    args = parser.parse_args(argv)
    if args.nf4 and (args.propose_profile or args.base_profile != "qwen2.5-3b"):
        parser.error("--nf4 requires evaluation with --base-profile qwen2.5-3b")
    if args.propose_profile:
        if not (args.snapshot and args.manifest and args.model_id and args.revision):
            parser.error("--propose-profile needs --snapshot, --manifest, --model-id and --revision")
        if args.split or args.out or args.adapter or args.base_profile:
            parser.error("--propose-profile does not evaluate")
        entry = propose_profile(args.propose_profile, args.snapshot, args.manifest, args.model_id, args.revision)
        print("UNAPPROVED proposal: the files match the manifest and the choice ids come from this snapshot's "
              "tokenizer, but nothing is trusted until a reviewed change adds the entry to APPROVED_BASES.",
              file=sys.stderr, flush=True)
        print(json.dumps(entry, indent=2, sort_keys=True), flush=True)
        return
    if not (args.split and args.out):
        parser.error("--split and --out are required")
    if (args.base_profile is None) != (args.snapshot is None):
        parser.error("--base-profile and --snapshot go together")
    if args.base_profile is not None and (args.base_profile not in APPROVED_BASES
                                          or args.base_profile == DEFAULT_PROFILE):
        parser.error("unknown --base-profile")
    if args.out.exists():
        raise SystemExit("Refusing to replace an existing record")
    base_dir = args.snapshot if args.snapshot else BASE
    check_output_location(args.out, [base_dir] + ([args.adapter] if args.adapter else []))
    if args.adapter:
        require_adapter_shape(args.adapter)
    adapter_sha = artifact_sha256(args.adapter) if args.adapter else None
    files = APPROVED_BASES[args.base_profile]["files"] if args.base_profile else None
    if args.nf4:
        from . import nf4
        from .pilot import exclusive_output
        from .train40 import Refused

        lock = args.out.parent / "pilot-lock.db"
        if lock.is_symlink() or args.out.name.lower() == lock.name:
            parser.error("invalid evaluation lock location")
        try:
            with exclusive_output(args.out):
                validate_snapshot(base_dir, files)
                scorer, runtime, ids, guard = nf4.load(
                    base_dir, args.adapter, args.out, APPROVED_BASES[args.base_profile], check_choice_boundaries
                )
                _publish(args, base_dir, files, adapter_sha, scorer, runtime, ids, guard)
        except Refused as exc:
            raise SystemExit(f"NF4 evaluation refused: {exc}") from None
        return
    scorer, runtime, token_ids = torch_scorer(args.adapter, base_dir=base_dir, files=files)
    _publish(args, base_dir, files, adapter_sha, scorer, runtime, token_ids)


def _publish(args, base_dir, files, adapter_sha, scorer, runtime, token_ids, guard=None):
    record = evaluate(args.split, scorer, adapter_sha256=adapter_sha, runtime=runtime,
                      choice_token_ids=token_ids, profile=args.base_profile)
    if args.adapter and artifact_sha256(args.adapter) != adapter_sha:
        raise SystemExit("Adapter changed during evaluation")
    try:  # the base must still be the pinned files when the record is published
        validate_snapshot(base_dir, files) if files is not None else validate_files(base_dir)
    except ValueError:
        raise SystemExit("Base snapshot changed during evaluation")
    if guard is not None:
        guard()
    write_record(record, args.out)
    print(record["run_id"], record["runtime"]["device"], flush=True)


if __name__ == "__main__":
    main()
