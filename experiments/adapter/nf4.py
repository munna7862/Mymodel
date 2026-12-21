"""Opt-in, single-prompt NF4 inference for the pinned Qwen profile. No training or registry access."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import time

from .train40 import Refused, json_file
from .train40_cuda import (
    LOAD_SECONDS, MAX_TOKENS, MIN_RUNNING_VRAM, MIN_START_VRAM, _choice_logits, _gpu, _guard,
)

SCORE_SECONDS = 300
MODE = "nf4_double_fp16"


def _check_adapter(adapter: Path, profile: dict) -> None:
    config = json_file(adapter / "adapter_config.json")
    if (config.get("base_model_name_or_path") != profile["model_id"]
            or config.get("revision") != profile["revision"]
            or config.get("peft_type") != "LORA" or config.get("task_type") != "CAUSAL_LM"
            or config.get("auto_mapping") or config.get("modules_to_save")
            or config.get("runtime_config") or config.get("layer_replication")
            or config.get("r") != 8 or config.get("target_modules") not in (
                ["q_proj", "v_proj"], ["v_proj", "q_proj"])):
        raise Refused("incompatible_adapter")


def _probe(torch, bnb):
    with torch.inference_mode():
        kernel = bnb.nn.Linear4bit(64, 64, compute_dtype=torch.float16,
                                  quant_type="nf4", compress_statistics=True).cuda()
        output = kernel(torch.ones((2, 64), device="cuda", dtype=torch.float16))
        if not torch.isfinite(output).all().item():
            raise Refused("four_bit_kernel_failed")


def _check_model(model, torch, bnb):
    layers = [m for m in model.modules() if isinstance(m, bnb.nn.Linear4bit)]
    if (not getattr(model, "is_loaded_in_4bit", False) or not layers
            or any(p.device.type != "cuda" for p in model.parameters())
            or any(m.compute_dtype != torch.float16 or m.weight.quant_type != "nf4"
                   or not m.weight.compress_statistics for m in layers)):
        raise Refused("four_bit_cuda_only_required")


def _score(prompts, tokenizer, model, torch, ids, boundaries, guard):
    def encode(text):
        return tokenizer.encode(text, add_special_tokens=False)

    results = []
    for prompt in prompts:
        guard()
        if boundaries(encode, [prompt]) != ids:
            raise Refused("choice_token_mismatch")
        tokens = tokenizer(prompt, add_special_tokens=False, return_tensors="pt")
        if not 0 < tokens.input_ids.shape[-1] <= MAX_TOKENS:
            raise Refused("token_budget_exceeded")
        values = _choice_logits(torch, model, tokens.to("cuda"), ids)
        results.append(values[0].tolist())
        guard()
    return results


def load(snapshot: Path, adapter: Path | None, destination: Path, profile: dict, boundaries):
    """Caller checks the snapshot before loading and once more before publishing."""
    if adapter is not None:
        _check_adapter(adapter, profile)
    uuid, _, _ = _gpu()
    os.environ.update(CUDA_VISIBLE_DEVICES=uuid, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
    try:
        import psutil
        import torch
        import bitsandbytes as bnb
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
        if adapter is not None:
            from peft import PeftModel
    except (ImportError, OSError):
        raise Refused("manual_cuda_dependencies_unavailable") from None

    deadline = time.monotonic() + LOAD_SECONDS

    def guard():
        return _guard(psutil, destination, deadline, uuid, MIN_RUNNING_VRAM)

    _guard(psutil, destination, deadline, uuid, MIN_START_VRAM)
    if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
        raise Refused("one_cuda_device_required")
    _probe(torch, bnb)
    torch.cuda.empty_cache()
    guard()
    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True, trust_remote_code=False)
    ids = boundaries(lambda text: tokenizer.encode(text, add_special_tokens=False), [])
    if ids != profile["choice_token_ids"]:
        raise Refused("choice_token_mismatch")
    config = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16)
    model = AutoModelForCausalLM.from_pretrained(
        snapshot, local_files_only=True, trust_remote_code=False, use_safetensors=True,
        quantization_config=config, device_map={"": 0}, dtype=torch.float16,
    )
    guard()
    _check_model(model, torch, bnb)
    if adapter is not None:
        model = PeftModel.from_pretrained(model, adapter, local_files_only=True, is_trainable=False)
        _check_model(model, torch, bnb)
    model.eval()
    guard()
    deadline = time.monotonic() + SCORE_SECONDS

    @torch.inference_mode()
    def scorer(prompts):
        return _score(prompts, tokenizer, model, torch, ids, boundaries, guard)

    runtime = {
        "device": f"cuda:0 {torch.cuda.get_device_name(0)}", "torch": torch.__version__,
        "cuda": torch.version.cuda, "quantization": MODE, "bitsandbytes": bnb.__version__,
        "batch_size": 1, "max_tokens": MAX_TOKENS,
        "nf4_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    return scorer, runtime, ids, guard
