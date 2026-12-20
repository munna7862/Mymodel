"""Run the isolated Sprint 37 experiment from the repository root with -m."""
from __future__ import annotations

import gc
import json
import os
from pathlib import Path
import subprocess
import time

from .diagnostics import SEED, labels, partitions, probes, score, select
from .pilot import BASE, TARGET, REVISION, Case, cases, compare, digest, exclusive_run, sample, validate_files

OUTPUT = Path("models/pilot-37")
CHOICES = "ABN"


def release_idle_pages() -> None:
    """Release unused resident pages of this Windows worker between model loads."""
    gc.collect()
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        trim = kernel.K32EmptyWorkingSet
        trim.argtypes = [wintypes.HANDLE]
        trim.restype = wintypes.BOOL
        if not trim(kernel.GetCurrentProcess()):
            raise ctypes.WinError(ctypes.get_last_error())


def run(folder: Path, *, replay_original: bool = True, transfer: bool = False) -> dict:
    validate_files(BASE)
    samples = [sample()]
    uuid = subprocess.check_output(["nvidia-smi", "-i", "0", "--query-gpu=uuid",
                                    "--format=csv,noheader"], timeout=4, text=True).strip()
    if not uuid.startswith("GPU-") or "," in uuid or "\n" in uuid:
        raise RuntimeError("Expected one GPU UUID")
    os.environ.update(CUDA_VISIBLE_DEVICES=uuid, HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      TOKENIZERS_PARALLELISM="false")
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if torch.cuda.device_count() != 1:
        raise RuntimeError("Expected one visible GPU")
    torch.set_num_threads(2)
    torch.cuda.set_per_process_memory_fraction(0.5)
    start = time.monotonic()

    def guard() -> None:
        if time.monotonic() - start > 600:
            raise RuntimeError("Experiment exceeded ten minutes")
        samples.append(sample())

    tokenizer = AutoTokenizer.from_pretrained(BASE, local_files_only=True, trust_remote_code=False)
    tokenizer.padding_side = "left"
    tokenizer.pad_token = tokenizer.eos_token
    answers = [tokenizer.encode(" " + c, add_special_tokens=False) for c in CHOICES]
    if any(len(x) != 1 for x in answers) or len({x[0] for x in answers}) != 3:
        raise ValueError("Expected distinct single-token completions")
    ids = torch.tensor([x[0] for x in answers], device="cuda")
    train, validation, test = partitions()
    original = cases()[1]
    groups = probes() if transfer else {}
    for row in (sum(groups.values(), []) if transfer else original + train + validation + test):
        prefix = tokenizer.encode(row.prompt(), add_special_tokens=False)
        full = tokenizer.encode(row.prompt() + " " + row.label, add_special_tokens=False)
        if len(prefix) > 96 or full != prefix + answers[CHOICES.index(row.label)]:
            raise ValueError("Training and evaluation token boundaries differ")

    def base():
        gc.collect()
        torch.cuda.empty_cache()
        release_idle_pages()
        guard()
        torch.manual_seed(SEED)
        return AutoModelForCausalLM.from_pretrained(
            BASE, local_files_only=True, use_safetensors=True, trust_remote_code=False,
            dtype=torch.float16, device_map={"": 0}, attn_implementation="eager",
        ).eval()

    def forward(model, rows: list[Case]):
        guard()
        encoded = tokenizer([x.prompt() for x in rows], add_special_tokens=False,
                            padding=True, return_tensors="pt").to("cuda")
        positions = (encoded.attention_mask.cumsum(-1) - 1).clamp_min(0)
        logits = model(**encoded, position_ids=positions, use_cache=False, logits_to_keep=1).logits
        values = logits[:, -1, ids].float()
        if not torch.isfinite(values).all().item():
            raise ValueError("Non-finite logits")
        return values

    @torch.inference_mode()
    def evaluate(model, rows: list[Case], batch: int = 12) -> dict:
        model.eval()
        values = torch.cat([forward(model, rows[i:i+batch]) for i in range(0, len(rows), batch)])
        probabilities = values.softmax(-1).cpu()
        top = values.topk(2).values
        return {"predictions": "".join(CHOICES[i] for i in values.argmax(-1).tolist()),
                "mean_probabilities": probabilities.mean(0).tolist(),
                "mean_margin": (top[:, 0] - top[:, 1]).mean().item()}

    if transfer:
        recorded = json.loads(Path("reports/sprint_37_learning.json").read_text(encoding="utf-8"))
        winner_dir = OUTPUT / "upper"
        config_hash = "3e70ecfcaa25277459f0de6561d40bc23f3a380409a5819f469d04109ed38671"
        if (recorded["selected"] != "upper" or digest(winner_dir / "adapter_config.json") != config_hash
                or digest(winner_dir / "adapter_model.safetensors") != recorded["weights_sha256"]):
            raise ValueError("Expected the frozen Sprint 37 adapter")
        adapted = PeftModel.from_pretrained(base(), winner_dir, local_files_only=True)
        tests = {}
        for key, rows in groups.items():
            with adapted.disable_adapter():
                before = evaluate(adapted, rows)["predictions"]
            after = evaluate(adapted, rows)["predictions"]
            tests[key] = dict(before=before, after=after, base=score(rows, before), adapter=score(rows, after))
        guard()
        return dict(weights_sha256=recorded["weights_sha256"], tests=tests,
                    max_temp_c=max(x.temp for x in samples), min_free_ram_mib=min(x.free_ram for x in samples),
                    min_free_vram_mib=min(x.free_vram for x in samples))

    def replay() -> dict:
        old = json.loads(Path("reports/sprint_36_adapter.json").read_text(encoding="utf-8"))
        for name, key in (("adapter_config.json", "adapter_config_sha256"),
                          ("adapter_model.safetensors", "weights_sha256")):
            if digest(TARGET / name) != old[key]:
                raise ValueError("Expected the recorded Sprint 36 adapter")
        model = base()
        before = evaluate(model, original, 1)
        adapted = PeftModel.from_pretrained(model, TARGET, local_files_only=True)
        after = evaluate(adapted, original, 1)
        if before["predictions"] != old["before"] or after["predictions"] != old["after"]:
            raise ValueError("Previous decisions did not reproduce")
        return {"base": before, "adapter": after}

    def fit(name: str, depth: int, steps: int, memorization: bool = False) -> dict:
        model = get_peft_model(base(), LoraConfig(
            task_type="CAUSAL_LM", r=8, lora_alpha=16, lora_dropout=0,
            target_modules=["q_proj", "v_proj"], layers_to_transform=list(range(30-depth, 30)),
        ))
        params = [p for p in model.parameters() if p.requires_grad]
        count = sum(p.numel() for p in params)
        if count != 15360 * depth or any("lora_" not in n for n, p in model.named_parameters()
                                        if p.requires_grad):
            raise ValueError("Unexpected trainable weights")
        optimizer = torch.optim.AdamW(params, lr=0.0005)
        norms, losses, checkpoints = [], [], []
        for step in range(steps):
            offset = (step % 3 if memorization else step) * 6
            rows = train[offset:offset+6]
            model.train()
            optimizer.zero_grad(set_to_none=True)
            targets = torch.tensor([CHOICES.index(x.label) for x in rows], device="cuda")
            loss = torch.nn.functional.cross_entropy(forward(model, rows), targets)
            loss.backward()
            norm = torch.nn.utils.clip_grad_norm_(params, 1.0, error_if_nonfinite=True)
            norms.append(norm.item())
            optimizer.step()
            losses.append(loss.item())
            if memorization and (step+1) % 12 == 0:
                pred = evaluate(model, train[:18])["predictions"]
                checkpoints.append(score(train[:18], pred)["accuracy"])
                if checkpoints[-1] == 1:
                    break
            if (step+1) % 84 == 0:
                print(name, step+1, sum(losses[-12:])/12, samples[-1], flush=True)
        updates = [p.norm().item() for n, p in model.named_parameters() if "lora_B" in n]
        if not max(norms) or not all(0 < x < float("inf") for x in updates):
            raise ValueError("Missing gradient or weight updates")
        evaluation = train[:18] if memorization else validation
        result = evaluate(model, evaluation)
        if not memorization:
            model.save_pretrained(folder / name, safe_serialization=True)
        return dict(name=name, depth=depth, parameters=count, steps=len(losses),
                    first_loss=losses[0], last_loss=losses[-1], max_grad_norm=max(norms),
                    min_update_norm=min(updates), checkpoints=checkpoints,
                    metrics=score(evaluation, result["predictions"]), **result)

    report = dict(seed=SEED, revision=REVISION, device=torch.cuda.get_device_name(),
                  torch=torch.__version__, tokens=ids.tolist(), replay=replay() if replay_original else None)
    print("Replay", report["replay"], flush=True)
    report["memorization"] = fit("memorization", 12, 120, True)
    print("Memorization", report["memorization"], flush=True)
    trials = [fit("upper", 12, 336), fit("all", 30, 336)]
    winner = trials[select(validation, [r["predictions"] for r in trials])]
    print("Validation", [x["metrics"] for x in trials], flush=True)
    model = base()
    candidate = PeftModel.from_pretrained(model, folder / winner["name"], local_files_only=True)
    if evaluate(candidate, validation)["predictions"] != winner["predictions"]:
        raise ValueError("Reload changed validation decisions")
    with candidate.disable_adapter():
        before = evaluate(candidate, test)
    after = evaluate(candidate, test)
    guard()
    for item in (before, after):
        item["metrics"] = score(test, item["predictions"])
    report.update(trials=trials, selected=winner["name"], reload_matches=True,
                  weights_sha256=digest(folder / winner["name"] / "adapter_model.safetensors"),
                  baseline=before, candidate=after, labels=labels(test),
                  paired=compare(labels(test), before["predictions"], after["predictions"]),
                  max_temp_c=max(x.temp for x in samples), min_free_ram_mib=min(x.free_ram for x in samples),
                  min_free_vram_mib=min(x.free_vram for x in samples), samples=len(samples),
                  peak_reserved_mib=torch.cuda.max_memory_reserved()/2**20,
                  elapsed_seconds=round(time.monotonic()-start, 2))
    return report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--without-replay", action="store_true",
                        help="Train from the pinned base without the local Sprint 36 artifacts.")
    parser.add_argument("--transfer", action="store_true", help="Evaluate the recorded winner without training.")
    args = parser.parse_args()
    with exclusive_run(OUTPUT.with_name("transfer-37") if args.transfer else OUTPUT) as staged:
        result = run(staged, replay_original=not args.without_replay, transfer=args.transfer)
        (staged / "report.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Transfer complete" if args.transfer else result["paired"], flush=True)
