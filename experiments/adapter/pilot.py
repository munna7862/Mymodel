"""Offline, fixed-size LoRA trial. Run from the repository root."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import random
import sqlite3
import statistics
import subprocess
import tempfile
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Iterator

BASE = Path("models/pilot-smol")
TARGET = Path("models/pilot-36")
REVISION = "12fd25f77366fa6b3b4b768ec3050bf629380bac"
HASHES = {
    "config.json": "8eb740e8bbe4cff95ea7b4588d17a2432deb16e8075bc5828ff7ba9be94d982a",
    "tokenizer.json": "9ca9acddb6525a194ec8ac7a87f24fbba7232a9a15ffa1af0c1224fcd888e47c",
    "tokenizer_config.json": "4ec77d44f62efeb38d7e044a1db318f6a939438425312dfa333b8382dbad98df",
    "model.safetensors": "5af571cbf074e6d21a03528d2330792e532ca608f24ac70a143f6b369968ab8c",
}
SEED = 3617


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_files(folder: Path) -> None:
    if {p.name for p in folder.iterdir()} != set(HASHES):
        raise ValueError("Expected the four pinned model files only")
    for name, expected in HASHES.items():
        if digest(folder / name) != expected:
            raise ValueError(f"Incorrect model file: {name}")


@dataclass(frozen=True)
class Case:
    question: str
    first: str
    second: str
    label: str

    def prompt(self) -> str:
        return ("Which source answers the question? Choose A, B, or N for neither.\n"
                f"{self.question}\nA: {self.first}\nB: {self.second}\nAnswer:")


def cases() -> tuple[list[Case], list[Case]]:
    rng = random.Random(SEED)

    def build(start: int, count: int) -> list[Case]:
        labels = list("ABN" * (count // 3))
        rng.shuffle(labels)
        rows = []
        for i, label in enumerate(labels, start):
            names = [f"Port{n}" for n in rng.sample(range(i * 10, i * 10 + 10), 3)]
            a, b = names[0] if label == "A" else names[1], names[0] if label == "B" else names[2]
            rows.append(Case(f"How many {names[0]} stations are open?",
                             f"{a} has {rng.randrange(20)} open stations.",
                             f"{b} has {rng.randrange(20)} open stations.", label))
        return rows

    return build(10, 48), build(58, 18)


def compare(labels: str, baseline: str, candidate: str) -> dict:
    if (set(labels) != set("ABN") or set(baseline + candidate) - set(labels)
            or len(labels) != len(baseline) or len(labels) != len(candidate)):
        raise ValueError("Invalid paired evidence decisions")

    def score(predictions: str) -> dict[str, float]:
        def accuracy(group: str) -> float:
            matches = [x == y for x, y in zip(labels, predictions) if x in group]
            return sum(matches) / len(matches)
        return {"accuracy": accuracy("ABN"), "source_accuracy": accuracy("AB"),
                "abstention_recall": accuracy("N")}

    paired = list(zip(labels, baseline, candidate))
    return {"baseline": score(baseline), "candidate": score(candidate),
            "gains": sum(b != y == c for y, b, c in paired),
            "regressions": sum(b == y != c for y, b, c in paired)}


@dataclass(frozen=True)
class Sample:
    ac: bool
    temp: int | None
    free_ram: int
    free_vram: int

    def check(self) -> None:
        if (self.ac is not True or self.temp is None or not 0 < self.temp < 78
                or not self.free_ram >= 4096 or not self.free_vram >= 1536):
            raise RuntimeError(f"Power, temperature or memory outside pilot limits: {self}")


def sample() -> Sample:
    import psutil

    line = subprocess.check_output([
        "nvidia-smi", "-i", "0", "--query-gpu=temperature.gpu,memory.free",
        "--format=csv,noheader,nounits",
    ], timeout=4, text=True)
    temp, free = map(int, line.strip().split(","))
    battery = psutil.sensors_battery()
    result = Sample(bool(battery and battery.power_plugged), temp,
                    psutil.virtual_memory().available // 2**20, free)
    result.check()
    return result


@contextmanager
def exclusive_output(target: Path) -> Iterator[None]:
    """Serialize pilot and evaluation runs sharing an output directory."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(target.parent / "pilot-lock.db", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise RuntimeError("Cannot acquire pilot lock") from exc
        if target.exists():
            raise FileExistsError(target)
        yield


@contextmanager
def exclusive_run(target: Path) -> Iterator[Path]:
    with exclusive_output(target):
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            staged = Path(tmp) / "candidate"
            staged.mkdir()
            yield staged
            staged.rename(target)


def trial(output: Path) -> dict:
    validate_files(BASE)
    samples = [sample()]
    uuid = subprocess.check_output(["nvidia-smi", "-i", "0", "--query-gpu=uuid",
                                    "--format=csv,noheader"], timeout=4, text=True).strip()
    if not uuid.startswith("GPU-") or "," in uuid or "\n" in uuid:
        raise RuntimeError("Expected a single NVIDIA device")
    os.environ.update(CUDA_VISIBLE_DEVICES=uuid, HF_HUB_OFFLINE="1",
                      TOKENIZERS_PARALLELISM="false", HF_HUB_DISABLE_TELEMETRY="1")
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from safetensors.torch import load_file
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if torch.cuda.device_count() != 1:
        raise RuntimeError("Expected one visible CUDA device")
    torch.set_num_threads(2)
    torch.manual_seed(SEED)
    torch.cuda.set_per_process_memory_fraction(0.5)
    started = time.monotonic()

    def guard() -> None:
        if time.monotonic() - started > 300:
            raise RuntimeError("Trial time limit reached")
        samples.append(sample())

    guard()
    tokenizer = AutoTokenizer.from_pretrained(BASE, local_files_only=True, trust_remote_code=False)
    train, test = cases()
    choices = "ABN"
    tokens = [tokenizer.encode(" " + c, add_special_tokens=False) for c in choices]
    if any(len(x) != 1 for x in tokens) or len({x[0] for x in tokens}) != 3:
        raise ValueError("Expected distinct single-token answers")
    indices = torch.tensor([x[0] for x in tokens], device="cuda")

    def load_base():
        guard()
        return AutoModelForCausalLM.from_pretrained(
            BASE, local_files_only=True, trust_remote_code=False, use_safetensors=True,
            dtype=torch.float16, device_map={"": 0}, attn_implementation="eager",
        ).eval()

    def inputs(row: Case):
        ids = tokenizer.encode(row.prompt(), add_special_tokens=False)
        if not 1 <= len(ids) <= 96:
            raise ValueError("Prompt outside fixed context budget")
        return torch.tensor([ids], device="cuda")

    model = load_base()

    def logits(row: Case):
        scores = model(input_ids=inputs(row), use_cache=False, logits_to_keep=1).logits[0, -1]
        if not torch.isfinite(scores).all().item():
            raise RuntimeError("Non-finite model output")
        return scores

    peaks = []

    @torch.inference_mode()
    def evaluate() -> tuple[str, float, float]:
        model.eval()
        guard()
        logits(train[0])  # Warm up outside the measured cases.
        peaks.append(torch.cuda.max_memory_reserved())
        torch.cuda.reset_peak_memory_stats()
        durations, predictions = [], []
        for row in test:
            guard()
            start = time.perf_counter()
            predictions.append(choices[logits(row)[indices].argmax().item()])
            durations.append((time.perf_counter() - start) * 1000)
        return ("".join(predictions), round(statistics.median(durations), 3),
                torch.cuda.max_memory_allocated() / 2**20)

    baseline, base_ms, base_mib = evaluate()
    guard()
    config = LoraConfig(task_type="CAUSAL_LM", r=4, lora_alpha=8, lora_dropout=0,
                        target_modules=["q_proj", "v_proj"], layers_to_transform=list(range(24, 30)))
    model = get_peft_model(model, config)
    model.train()
    parameters = [p for p in model.parameters() if p.requires_grad]
    count = sum(p.numel() for p in parameters)
    if not 0 < count < 100_000 or any("lora_" not in n for n, p in model.named_parameters() if p.requires_grad):
        raise RuntimeError("Unexpected trainable parameters")
    optimizer = torch.optim.AdamW(parameters, lr=0.001)
    losses = []
    for row in train:
        guard()
        optimizer.zero_grad(set_to_none=True)
        scores = logits(row)
        label = indices[choices.index(row.label)]
        loss = torch.nn.functional.cross_entropy(scores.float().unsqueeze(0), label.view(1))
        loss.backward()
        torch.nn.utils.clip_grad_norm_(parameters, 1.0, error_if_nonfinite=True)
        optimizer.step()
        losses.append(loss.item())

    guard()
    model.save_pretrained(output, safe_serialization=True)
    weights = output / "adapter_model.safetensors"
    tensors = load_file(weights)
    if (len(tensors) != 24 or not all(torch.isfinite(t).all() for t in tensors.values())
            or not any("lora_B" in k and torch.count_nonzero(t) for k, t in tensors.items())):
        raise RuntimeError("Missing, invalid or unchanged low-rank weights")
    before_reload, _, _ = evaluate()
    del optimizer, parameters, model, scores, loss
    torch.cuda.empty_cache()
    model = PeftModel.from_pretrained(load_base(), output, local_files_only=True)
    candidate, candidate_ms, candidate_mib = evaluate()
    if candidate != before_reload:
        raise RuntimeError("Saved adapter did not reproduce decisions")
    guard()
    labels = "".join(x.label for x in test)
    return {
        "base": "HuggingFaceTB/SmolLM2-135M-Instruct", "revision": REVISION,
        "weights_sha256": digest(weights), "weights_bytes": weights.stat().st_size,
        "adapter_config_sha256": digest(output / "adapter_config.json"),
        "torch": torch.__version__, "device": torch.cuda.get_device_name(),
        "seed": SEED, "steps": len(losses), "trainable_parameters": count,
        "mean_training_loss": statistics.mean(losses), "reload_matches": True,
        "labels": labels, "before": baseline, "after": candidate,
        "paired": compare(labels, baseline, candidate),
        "median_ms": {"baseline": base_ms, "reloaded": candidate_ms},
        "evaluation_peak_allocated_mib": {"baseline": base_mib, "reloaded": candidate_mib},
        "samples": len(samples), "max_temp_c": max(x.temp for x in samples),
        "min_free_vram_mib": min(x.free_vram for x in samples),
        "min_free_ram_mib": min(x.free_ram for x in samples),
        "peak_reserved_mib": max(*peaks, torch.cuda.max_memory_reserved()) / 2**20,
        "elapsed_seconds": round(time.monotonic() - started, 2),
    }


if __name__ == "__main__":
    with exclusive_run(TARGET) as staging:
        result = trial(staging)
        summary = json.dumps(result, indent=2, allow_nan=False)
        (staging / "report.json").write_text(summary + "\n", encoding="utf-8")
    print(summary)
