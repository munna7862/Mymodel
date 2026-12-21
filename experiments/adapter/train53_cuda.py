"""Explicit, optional Sprint 53 CUDA runner for balanced 3B QLoRA training.

Reuses Sprint 40 snapshot verification, hardware guards, NF4 double FP16 loading, and
two-file machine-independent adapter packaging. Never reads held-out test splits.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import time
from typing import Any, Optional

from . import nf4
from .evaluate import check_choice_boundaries
from .evidence import SLICES, generate_partition
from .pilot import exclusive_run
from .train39 import CHOICES, use_split
from .train40 import Refused, json_file, verify_snapshot
from .train40_cuda import (
    LOAD_SECONDS,
    MAX_TOKENS,
    MIB,
    MIN_RUNNING_VRAM,
    MIN_START_VRAM,
    _adapter_report,
    _artifact,
    _check_reload,
    _choice_logits,
    _gpu,
    _guard,
    _target,
)
from .train53 import (
    DEFAULT_LR,
    DEFAULT_SEED,
    DEFAULT_STEPS,
    EXPECTED_VALIDATION_PROMPTS,
    LORA_CONFIG,
    balanced_family_schedule,
    check_regression_gate,
    compare_candidates,
    evaluate_validation,
    lr_multiplier,
    render_comparison_markdown,
    schedule_summary,
    stratified_validation_subset,
    validate_hyperparameters,
)

TRAIN_SECONDS = 900


def _is_unit_float(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and 0.0 <= float(value) <= 1.0
    )


def _valid_choice_counts(counts: Any) -> bool:
    return (
        isinstance(counts, dict)
        and set(counts) == set(CHOICES)
        and all(type(counts[c]) is int and counts[c] >= 0 for c in CHOICES)
        and sum(counts.values()) == EXPECTED_VALIDATION_PROMPTS
    )


def _load_baseline_validation(path: Path, verified: dict[str, Any]) -> dict[str, Any]:
    data = json_file(path)
    if data.get("snapshot") != verified:
        raise Refused("baseline_snapshot_mismatch")
    if data.get("quantization") != nf4.MODE:
        raise Refused("baseline_quantization_mismatch")
    candidate = data["baseline_validation"] if "baseline_validation" in data else data.get("validation")
    if not isinstance(candidate, dict):
        raise Refused("invalid_baseline_validation")
    overall = candidate.get("overall")
    by_slice = candidate.get("by_slice")
    if (
        not isinstance(overall, dict)
        or not isinstance(by_slice, dict)
        or type(overall.get("prompts")) is not int
        or overall["prompts"] != EXPECTED_VALIDATION_PROMPTS
        or not _is_unit_float(overall.get("accuracy"))
        or not _is_unit_float(overall.get("ab_skew"))
        or not _is_unit_float(overall.get("max_choice_share"))
        or not _valid_choice_counts(overall.get("choice_counts"))
        or set(by_slice) != set(SLICES)
        or not all(
            isinstance(by_slice[k], dict) and _is_unit_float(by_slice[k].get("accuracy"))
            for k in SLICES
        )
    ):
        raise Refused("invalid_baseline_validation")
    return candidate


def run_balanced_trial(
    snapshot: Path,
    manifest: Path,
    verified: dict[str, Any],
    output: Path,
    *,
    steps: int = DEFAULT_STEPS,
    learning_rate: float = DEFAULT_LR,
    seed: int = DEFAULT_SEED,
    baseline_validation_path: Optional[Path] = None,
) -> dict[str, Any]:
    validate_hyperparameters(steps, learning_rate)
    output = _target(snapshot, manifest, output)
    baseline_from_file = (
        _load_baseline_validation(baseline_validation_path, verified)
        if baseline_validation_path is not None
        else None
    )
    uuid, _, _ = _gpu()
    os.environ.update(
        CUDA_VISIBLE_DEVICES=uuid,
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TOKENIZERS_PARALLELISM="false",
    )
    try:
        import psutil
        import torch
        import bitsandbytes as bnb
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    except (ImportError, OSError):
        raise Refused("manual_cuda_dependencies_unavailable") from None

    train_rows = use_split(generate_partition("train"), "train")
    valid_rows = use_split(generate_partition("validation"), "validation")
    schedule = balanced_family_schedule(train_rows, steps=steps, seed=seed)
    sched_info = schedule_summary(schedule)
    reload_rows = stratified_validation_subset(valid_rows)

    with exclusive_run(output) as stage:
        load_deadline = time.monotonic() + LOAD_SECONDS
        start = _guard(psutil, output, load_deadline, uuid, MIN_START_VRAM)
        if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
            raise Refused("one_cuda_device_required")
        torch.set_num_threads(2)
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)

        try:
            kernel = bnb.nn.Linear4bit(
                64, 64, compute_dtype=torch.float16, quant_type="nf4", compress_statistics=True,
            ).cuda()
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
        qconfig = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.float16,
        )
        model = AutoModelForCausalLM.from_pretrained(
            snapshot,
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
            quantization_config=qconfig,
            device_map={"": 0},
            dtype=torch.float16,
        )
        _guard(psutil, output, load_deadline, uuid, MIN_RUNNING_VRAM)
        if (
            not getattr(model, "is_loaded_in_4bit", False)
            or not any(isinstance(m, bnb.nn.Linear4bit) for m in model.modules())
            or any(p.device.type != "cuda" for p in model.parameters())
        ):
            raise Refused("four_bit_cuda_only_required")

        model.config.use_cache = False
        model = prepare_model_for_kbit_training(
            model,
            use_gradient_checkpointing=True,
            gradient_checkpointing_kwargs={"use_reentrant": False},
        )
        model.get_input_embeddings().to(dtype=torch.float16)
        model.get_output_embeddings().to(dtype=torch.float16)
        model = get_peft_model(model, LoraConfig(**LORA_CONFIG))

        prompts_to_check = [row.prompt() for row in valid_rows]
        for batch in schedule:
            prompts_to_check.extend(row.prompt() for row in batch)
        token_ids = tuple(
            check_choice_boundaries(
                lambda text: tokenizer.encode(text, add_special_tokens=False),
                prompts_to_check,
            )
        )

        trainable = [(name, param) for name, param in model.named_parameters() if param.requires_grad]
        if not trainable or any("lora_" not in name for name, _ in trainable):
            raise Refused("unexpected_trainable_parameters")
        params = [param for _, param in trainable]
        before = [(param, param.detach().clone()) for name, param in trainable if "lora_B" in name]

        train_deadline = time.monotonic() + TRAIN_SECONDS

        def logits(row):
            res = _guard(psutil, output, train_deadline, uuid, MIN_RUNNING_VRAM)
            tokens = tokenizer(row.prompt(), add_special_tokens=False, return_tensors="pt").to("cuda")
            if not 0 < tokens.input_ids.shape[-1] <= MAX_TOKENS:
                raise Refused("token_budget_exceeded")
            return _choice_logits(torch, model, tokens, token_ids), res

        def score_rows(rows):
            preds: list[dict[str, str]] = []
            with torch.inference_mode():
                for row in rows:
                    values, _ = logits(row)
                    choice = CHOICES[values.argmax(-1).item()]
                    preds.append({"id": row.id, "choice": choice})
            return preds

        model.eval()
        if baseline_from_file is not None:
            baseline_validation = baseline_from_file
        else:
            with model.disable_adapter():
                baseline_validation = evaluate_validation(valid_rows, score_rows(valid_rows))

        optimizer = torch.optim.AdamW(params, lr=learning_rate)
        scheduler = torch.optim.lr_scheduler.LambdaLR(
            optimizer,
            lambda step_idx: lr_multiplier(step_idx, steps),
        )
        scaler = torch.amp.GradScaler("cuda")
        learning_curve: list[dict[str, Any]] = []
        skipped_overflow = 0
        max_allowed_skips = max(2, steps // 4)

        model.train()
        for step_idx, family in enumerate(schedule, 1):
            optimizer.zero_grad(set_to_none=True)
            step_loss = 0.0
            step_res = start
            denom = float(len(family))
            for row in family:
                values, step_res = logits(row)
                label = torch.tensor([CHOICES.index(row.choice)], device="cuda")
                row_loss = torch.nn.functional.cross_entropy(values, label) / denom
                if not math.isfinite(row_loss.item()):
                    raise Refused("nonfinite_loss")
                step_loss += row_loss.item()
                scaler.scale(row_loss).backward()

            scale_before = scaler.get_scale()
            scaler.unscale_(optimizer)
            grad_norm_tensor = torch.nn.utils.clip_grad_norm_(params, 1.0, error_if_nonfinite=False)
            grad_norm = float(grad_norm_tensor)
            finite_grad = math.isfinite(grad_norm)
            current_lr = optimizer.param_groups[0]["lr"]
            scaler.step(optimizer)
            scaler.update()
            scale_after = scaler.get_scale()
            skipped = (not finite_grad) or (scale_after < scale_before)
            if skipped:
                skipped_overflow += 1
                if skipped_overflow > max_allowed_skips:
                    raise Refused("excessive_gradient_overflow")
            else:
                scheduler.step()

            learning_curve.append({
                "step": step_idx,
                "slice": family[0].slice,
                "family": family[0].family,
                "rows": len(family),
                "loss": step_loss,
                "lr": current_lr,
                "grad_norm": grad_norm if finite_grad else None,
                "skipped": skipped,
                "temperature_c": step_res["temperature_c"],
                "free_vram_mib": step_res["free_vram_mib"],
            })

        if not before or not any((param - initial).float().norm().item() > 0 for param, initial in before):
            raise Refused("no_finite_adapter_update")

        model.eval()
        candidate_validation = evaluate_validation(valid_rows, score_rows(valid_rows))
        regression_gate = check_regression_gate(baseline_validation, candidate_validation)

        def predict_reload() -> list[int]:
            with torch.inference_mode():
                return [logits(row)[0].argmax(-1).item() for row in reload_rows]

        reload_expected = predict_reload()
        artifact = stage / "adapter"
        model.save_pretrained(artifact, safe_serialization=True)
        _artifact(artifact, verified)
        del optimizer, scheduler, scaler, before
        torch.cuda.empty_cache()
        _guard(psutil, output, train_deadline, uuid, MIN_RUNNING_VRAM)
        _check_reload(model, artifact, predict_reload, reload_expected)
        adapter_report = _adapter_report(artifact)
        final_resources = _guard(psutil, output, train_deadline, uuid, MIN_RUNNING_VRAM)

        _, after = verify_snapshot(snapshot, manifest, verified["model_id"], verified["revision"])
        if after != verified:
            raise Refused("snapshot_changed")

        run_label = f"s{steps}-lr{learning_rate:.0e}-seed{seed}"
        report = {
            "status": "completed",
            "schema": "nova.sprint53_run/1",
            "run_label": run_label,
            "ran_cuda": True,
            "snapshot": verified,
            **adapter_report,
            "lora_config": LORA_CONFIG,
            "quantization": "nf4_double_fp16",
            "gpu": torch.cuda.get_device_name(),
            "peak_cuda_reserved_mib": torch.cuda.max_memory_reserved() // MIB,
            "phase_budgets_seconds": [LOAD_SECONDS, TRAIN_SECONDS],
            "max_tokens": MAX_TOKENS,
            "steps": steps,
            "learning_rate": learning_rate,
            "seed": seed,
            "schedule": sched_info,
            "skipped_overflow_steps": skipped_overflow,
            "training_loss_first": learning_curve[0]["loss"],
            "training_loss_last": learning_curve[-1]["loss"],
            "learning_curve": learning_curve,
            "baseline_validation": baseline_validation,
            "validation": candidate_validation,
            "regression_gate": regression_gate,
            "validation_reload_match": True,
            "reload_subset_rows": len(reload_rows),
            "heldout_used": False,
            "promotion_allowed": False,
            "torch": torch.__version__,
            "cuda": torch.version.cuda,
            "bitsandbytes": bnb.__version__,
            "resources_start": start,
            "resources_end": final_resources,
        }
        (stage / "report.json").write_text(
            json.dumps(report, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8",
        )
        (stage / "learning_curve.json").write_text(
            json.dumps(learning_curve, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8",
        )
        comparison = compare_candidates([report])
        (stage / "summary.md").write_text(
            render_comparison_markdown(comparison), encoding="utf-8",
        )
    return report
