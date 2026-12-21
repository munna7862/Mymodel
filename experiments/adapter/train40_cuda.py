"""Explicit, optional QLoRA smoke trial. No dependencies are installed by the runner."""
from __future__ import annotations

from hashlib import file_digest
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from .evidence import generate_partition
from .pilot import exclusive_run
from .train39 import CHOICES, FILES, adapter_digest, choices_in_context, use_split
from .train40 import Refused, verify_snapshot

MIB = 2**20
MIN_START_VRAM = 3600
MIN_RUNNING_VRAM = 256
MIN_RAM = 6144
MIN_DISK = 2048
MAX_TEMP = 78
LOAD_SECONDS = 300
TRAIN_SECONDS = 300
MAX_TOKENS = 512
STEPS = 12
SEED = 4001


def _gpu() -> tuple[str, int, int]:
    try:
        line = subprocess.check_output(
            ["nvidia-smi", "-i", "0", "--query-gpu=uuid,temperature.gpu,memory.free",
             "--format=csv,noheader,nounits"], timeout=4, text=True, stderr=subprocess.DEVNULL,
        ).strip()
        uuid, temp, mem = (item.strip() for item in line.split(","))
        if not re.fullmatch(r"GPU-[0-9a-fA-F-]+", uuid):
            raise ValueError
        return uuid, int(temp), int(mem)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Refused("nvidia_telemetry_unavailable") from None


def _guard(psutil, output: Path, deadline: float, uuid: str, minimum_vram: int) -> dict:
    if time.monotonic() >= deadline:
        raise Refused("phase_time_budget_exceeded")
    current, temp, free_vram = _gpu()
    battery = psutil.sensors_battery()
    free_ram = psutil.virtual_memory().available // MIB
    free_disk = shutil.disk_usage(output.parent).free // MIB
    if current != uuid:
        raise Refused("gpu_identity_changed")
    if battery is None or battery.power_plugged is not True:
        raise Refused("ac_power_unconfirmed")
    if not 0 < temp < MAX_TEMP:
        raise Refused("gpu_temperature")
    if free_vram < minimum_vram:
        raise Refused("free_vram_below_threshold")
    if free_ram < MIN_RAM or free_disk < MIN_DISK:
        raise Refused("ram_or_disk_below_threshold")
    return {"temperature_c": temp, "free_ram_mib": free_ram, "free_vram_mib": free_vram}


def _target(snapshot: Path, manifest: Path, output: Path) -> Path:
    # Resolve only existing paths: Windows may preserve 8.3 aliases when
    # resolving a nonexistent leaf, defeating a containment comparison.
    if (output.is_symlink() or not output.name or output.name.endswith((" ", "."))
            or ":" in output.name):
        raise Refused("invalid_output")
    try:
        parent = output.parent.resolve(strict=True)
        base = snapshot.resolve(strict=True)
        manifest_path = manifest.resolve(strict=True)
    except (OSError, RuntimeError):
        raise Refused("invalid_output") from None
    output = parent / output.name
    folded = Path(os.path.normcase(str(output)))
    if (not parent.is_dir() or folded.is_relative_to(Path(os.path.normcase(str(base))))
            or folded == Path(os.path.normcase(str(manifest_path)))):
        raise Refused("invalid_output")
    if output.exists() or output.is_symlink():
        raise Refused("output_already_exists")
    return output


def _artifact(adapter: Path, verified: dict) -> None:
    (adapter / "README.md").unlink(missing_ok=True)
    if {p.name for p in adapter.iterdir()} != set(FILES) or any(
        not p.is_file() or p.is_symlink() for p in adapter.iterdir()
    ):
        raise Refused("unexpected_adapter_shape")
    config_path = adapter / "adapter_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["base_model_name_or_path"] = verified["model_id"]
    config["revision"] = verified["revision"]
    # PEFT has no need to persist optional runtime paths in this experiment.
    if config.get("auto_mapping") or config.get("modules_to_save"):
        raise Refused("unexpected_adapter_metadata")
    config_path.write_text(json.dumps(config, sort_keys=True) + "\n", encoding="utf-8")


def _adapter_report(artifact: Path) -> dict:
    digest = adapter_digest(artifact)
    hashes = {}
    for name in FILES:
        with (artifact / name).open("rb") as fd:
            hashes[name] = file_digest(fd, "sha256").hexdigest()
    return {"adapter_sha256": digest, "adapter_files_sha256": hashes}


def _check_reload(model, artifact: Path, predict, expected: list[int]) -> None:
    model.load_adapter(str(artifact), adapter_name="verify_saved", is_trainable=False,
                       local_files_only=True)
    model.set_adapter("verify_saved")
    model.eval()
    if predict() != expected:
        raise Refused("saved_adapter_predictions_changed")


def _choice_logits(torch, model, tokens, token_ids):
    # PEFT keeps norms in FP32 while Qwen's tied output head uses FP16.
    with torch.autocast(device_type="cuda", dtype=torch.float16):
        result = model(**tokens, use_cache=False, logits_to_keep=1).logits
    values = result[:, -1, list(token_ids)].float()
    if not torch.isfinite(values).all().item():
        raise Refused("nonfinite_logits")
    return values


def trial(snapshot: Path, manifest: Path, verified: dict, output: Path) -> dict:
    output = _target(snapshot, manifest, output)
    uuid, _, _ = _gpu()
    os.environ.update(CUDA_VISIBLE_DEVICES=uuid, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
    try:
        import psutil
        import torch
        import bitsandbytes as bnb
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    except (ImportError, OSError):
        raise Refused("manual_cuda_dependencies_unavailable") from None

    with exclusive_run(output) as stage:
        load_deadline = time.monotonic() + LOAD_SECONDS
        start = _guard(psutil, output, load_deadline, uuid, MIN_START_VRAM)
        if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
            raise Refused("one_cuda_device_required")
        torch.set_num_threads(2)
        torch.manual_seed(SEED)
        torch.cuda.manual_seed_all(SEED)
        try:
            kernel = bnb.nn.Linear4bit(64, 64, compute_dtype=torch.float16,
                                       quant_type="nf4", compress_statistics=True).cuda()
            x = torch.ones((2, 64), device="cuda", dtype=torch.float16, requires_grad=True)
            y = kernel(x)
            y.float().mean().backward()
            if x.grad is None or not torch.isfinite(x.grad).all().item():
                raise Refused("four_bit_kernel_failed")
            torch.cuda.synchronize()
        except (RuntimeError, TypeError, NotImplementedError, AttributeError):
            raise Refused("four_bit_kernel_failed") from None
        del x, y, kernel
        torch.cuda.empty_cache()
        _guard(psutil, output, load_deadline, uuid, MIN_RUNNING_VRAM)
        tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True, trust_remote_code=False)
        qconfig = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                     bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16)
        model = AutoModelForCausalLM.from_pretrained(
            snapshot, local_files_only=True, trust_remote_code=False, use_safetensors=True,
            quantization_config=qconfig, device_map={"": 0}, dtype=torch.float16,
        )
        _guard(psutil, output, load_deadline, uuid, MIN_RUNNING_VRAM)
        if not getattr(model, "is_loaded_in_4bit", False) or (
            not any(isinstance(m, bnb.nn.Linear4bit) for m in model.modules())
        ) or any(p.device.type != "cuda" for p in model.parameters()):
            raise Refused("four_bit_cuda_only_required")
        model.config.use_cache = False
        model = prepare_model_for_kbit_training(
            model, use_gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False},
        )
        model.get_input_embeddings().to(dtype=torch.float16)
        model.get_output_embeddings().to(dtype=torch.float16)
        model = get_peft_model(model, LoraConfig(task_type="CAUSAL_LM", r=8, lora_alpha=16,
                                                target_modules=["q_proj", "v_proj"], lora_dropout=0))
        train_deadline = time.monotonic() + TRAIN_SECONDS
        train = use_split(generate_partition("train")[:STEPS], "train")
        valid = use_split(generate_partition("validation")[:STEPS], "validation")
        token_ids = choices_in_context(tokenizer, train + valid)
        trainable = [(n, p) for n, p in model.named_parameters() if p.requires_grad]
        if not trainable or any("lora_" not in name for name, _ in trainable):
            raise Refused("unexpected_trainable_parameters")
        before = [(p, p.detach().clone()) for n, p in trainable if "lora_B" in n]
        optimizer = torch.optim.AdamW([p for _, p in trainable], lr=0.0005)
        losses = []
        def logits(row):
            _guard(psutil, output, train_deadline, uuid, MIN_RUNNING_VRAM)
            tokens = tokenizer(row.prompt(), add_special_tokens=False, return_tensors="pt").to("cuda")
            if tokens.input_ids.shape[-1] > MAX_TOKENS:
                raise Refused("token_budget_exceeded")
            return _choice_logits(torch, model, tokens, token_ids)
        model.train()
        for row in train:
            optimizer.zero_grad(set_to_none=True)
            label = torch.tensor([CHOICES.index(row.choice)], device="cuda")
            loss = torch.nn.functional.cross_entropy(logits(row), label)
            loss.backward()
            torch.nn.utils.clip_grad_norm_([p for _, p in trainable], 1, error_if_nonfinite=True)
            optimizer.step()
            losses.append(loss.item())
        if not before or not all(math.isfinite(x) for x in losses) or not any(
            (p - initial).float().norm().item() > 0 for p, initial in before
        ):
            raise Refused("no_finite_adapter_update")
        def predict():
            with torch.inference_mode():
                return [logits(row).argmax(-1).item() for row in valid]

        model.eval()
        predictions = predict()
        validation_correct = sum(
            CHOICES[index] == row.choice for index, row in zip(predictions, valid, strict=True)
        )
        artifact = stage / "adapter"
        model.save_pretrained(artifact, safe_serialization=True)
        _artifact(artifact, verified)
        del optimizer, before
        torch.cuda.empty_cache()
        _guard(psutil, output, train_deadline, uuid, MIN_RUNNING_VRAM)
        _check_reload(model, artifact, predict, predictions)
        adapter_report = _adapter_report(artifact)
        final_resources = _guard(psutil, output, train_deadline, uuid, MIN_RUNNING_VRAM)
        _, after = verify_snapshot(snapshot, manifest, verified["model_id"], verified["revision"])
        if after != verified:
            raise Refused("snapshot_changed")
        report = {
            "status": "completed", "ran_cuda": True, "snapshot": verified,
            **adapter_report, "validation_reload_match": True,
            "quantization": "nf4_double_fp16", "gpu": torch.cuda.get_device_name(),
            "peak_cuda_reserved_mib": torch.cuda.max_memory_reserved() // MIB, "phase_budgets_seconds": [LOAD_SECONDS, TRAIN_SECONDS], "max_tokens": MAX_TOKENS,
            "steps": len(losses), "validation": {"correct": validation_correct, "count": len(valid)},
            "training_loss_first": losses[0], "training_loss_last": losses[-1],
            "torch": torch.__version__, "cuda": torch.version.cuda, "bitsandbytes": bnb.__version__,
            "resources_start": start, "resources_end": final_resources,
        }
        (stage / "report.json").write_text(json.dumps(report, sort_keys=True, allow_nan=False) + "\n",
                                           encoding="utf-8")
    return report
