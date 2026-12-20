"""Opt-in real CUDA backend using the existing isolated, offline pilot environment."""
from __future__ import annotations

import gc
import os
from pathlib import Path
import re
import subprocess
import time

from .pilot import BASE, sample, validate_files
from .train39 import CHOICES, FILES, SEED, Config, Trial, choices_in_context, use_split


class CudaBackend:
    def __init__(self):
        validate_files(BASE)
        self.samples = [sample()]
        uuid = subprocess.check_output(
            ["nvidia-smi", "-i", "0", "--query-gpu=uuid", "--format=csv,noheader"],
            timeout=4, text=True,
        ).strip()
        if not re.fullmatch(r"GPU-[0-9a-fA-F-]+", uuid):
            raise RuntimeError("Expected exactly one NVIDIA GPU UUID")
        os.environ.update(CUDA_VISIBLE_DEVICES=uuid, HF_HUB_OFFLINE="1",
                          TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                          TOKENIZERS_PARALLELISM="false")

        import torch
        from peft import LoraConfig, PeftModel, get_peft_model
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if torch.cuda.device_count() != 1:
            raise RuntimeError("Expected one visible GPU")
        torch.set_num_threads(2)
        torch.cuda.set_per_process_memory_fraction(0.5)
        self.torch = torch
        self.lora, self.peft_model, self.wrap = LoraConfig, PeftModel, get_peft_model
        self.auto_model = AutoModelForCausalLM
        self.started = time.monotonic()
        self.tokenizer = AutoTokenizer.from_pretrained(BASE, local_files_only=True, trust_remote_code=False)
        self.tokenizer.padding_side = "left"
        self.tokenizer.pad_token = self.tokenizer.eos_token

    def guard(self) -> None:
        if time.monotonic() - self.started > 600:
            raise RuntimeError("Pilot exceeded its cooperative ten-minute limit")
        self.samples.append(sample())

    def base(self):
        gc.collect()
        self.torch.cuda.empty_cache()
        self.guard()
        self.torch.manual_seed(SEED)
        return self.auto_model.from_pretrained(
            BASE, local_files_only=True, use_safetensors=True, trust_remote_code=False,
            dtype=self.torch.float16, device_map={"": 0}, attn_implementation="eager").eval()

    def forward(self, model, rows, ids):
        torch = self.torch
        self.guard()
        tokens = self.tokenizer([r.prompt() for r in rows], add_special_tokens=False,
                                padding=True, return_tensors="pt").to("cuda")
        positions = (tokens.attention_mask.cumsum(-1) - 1).clamp_min(0)
        logits = model(**tokens, position_ids=positions, use_cache=False, logits_to_keep=1).logits
        values = logits[:, -1, list(ids)].float()
        if not torch.isfinite(values).all().item():
            raise ValueError("Non-finite logits")
        return values

    def predict(self, model, rows, ids):
        model.eval()
        predictions = []
        with self.torch.inference_mode():
            for i in range(0, len(rows), 12):
                batch = rows[i:i+12]
                best = self.forward(model, batch, ids).argmax(-1).tolist()
                predictions.extend({"id": row.id, "choice": CHOICES[j]}
                                   for row, j in zip(batch, best, strict=True))
        return predictions

    def fit(self, config: Config, batches, validation, adapter: Path | None, *, memorize: bool) -> Trial:
        torch = self.torch
        training = use_split([row for batch in batches for row in batch], "train")
        validation = use_split(validation, "train" if memorize else "validation")
        ids = choices_in_context(self.tokenizer, training + validation)
        self.answer_ids = ids
        model = self.wrap(self.base(), self.lora(
            task_type="CAUSAL_LM", r=8, lora_alpha=16, lora_dropout=0,
            target_modules=["q_proj", "v_proj"],
            layers_to_transform=list(range(30 - config.layers, 30))))
        named = list(model.named_parameters())
        trainable = [p for name, p in named if p.requires_grad and "lora_" in name]
        frozen = [(p, p._version) for name, p in named if "lora_" not in name]
        total = sum(p.numel() for p in trainable)
        if total != 15360 * config.layers or any(p.requires_grad for p, _ in frozen):
            raise ValueError("Unexpected trainable parameters")
        before = {name: p.detach().clone() for name, p in named if "lora_B" in name}
        if not before:
            raise ValueError("No trainable adapter B matrices")
        optimizer = torch.optim.AdamW(trainable, lr=0.0005)
        gradients, losses = [], []
        steps = 120 if memorize else len(batches)
        for step in range(steps):
            rows = batches[step % len(batches)]
            model.train()
            optimizer.zero_grad(set_to_none=True)
            labels = torch.tensor([CHOICES.index(row.choice) for row in rows], device="cuda")
            values = self.forward(model, rows, ids)
            loss = torch.nn.functional.cross_entropy(values, labels)
            if not torch.isfinite(loss).item():
                raise ValueError("Non-finite training loss")
            loss.backward()
            norm = torch.nn.utils.clip_grad_norm_(trainable, 1.0, error_if_nonfinite=True)
            optimizer.step()
            gradients.append(norm.item())
            losses.append(loss.item())
            if memorize and (step + 1) % 12 == 0 and all(
                p["choice"] == row.choice
                for p, row in zip(self.predict(model, validation, ids), validation, strict=True)
            ):
                break
        if any(p.grad is not None or p._version != version for p, version in frozen):
            raise ValueError("The frozen base changed during training")
        delta = [(p.detach() - before[name]).float().norm().item() for name, p in named if name in before]
        if not all(0 < d < float("inf") for d in delta):
            raise ValueError("An adapter B matrix failed to update finitely")
        preds = self.predict(model, validation, ids)
        if adapter is not None:
            self.guard()
            model.save_pretrained(adapter, safe_serialization=True)
            # PEFT writes a model card; reports and cards do not belong to the loader artifact.
            (adapter / "README.md").unlink(missing_ok=True)
            if {p.name for p in adapter.iterdir()} != set(FILES):
                raise ValueError("Unexpected PEFT loader artifact shape")
        return Trial(config.name, total, len(losses), losses[0], losses[-1], max(gradients), min(delta), preds)

    def predict_saved(self, adapter: Path, validation):
        use_split(validation, "validation")
        ids = choices_in_context(self.tokenizer, validation)
        model = self.peft_model.from_pretrained(self.base(), adapter, local_files_only=True)
        return self.predict(model, validation, ids)

    def details(self) -> dict:
        self.guard()
        return {
            "backend": "cuda", "name": self.torch.cuda.get_device_name(),
            "torch": self.torch.__version__, "cuda": self.torch.version.cuda,
            "answer_token_ids": list(self.answer_ids),
            "max_temp_c": max(s.temp for s in self.samples),
            "min_free_ram_mib": min(s.free_ram for s in self.samples),
            "min_free_vram_mib": min(s.free_vram for s in self.samples),
            "peak_reserved_mib": self.torch.cuda.max_memory_reserved() / 2**20,
        }
