"""Check a local pilot against the recorded trial without loading a language model."""
from __future__ import annotations

import json
from pathlib import Path

from pilot import TARGET, cases, compare, digest


def verify(report_path: Path) -> dict:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    for filename, key in (("adapter_model.safetensors", "weights_sha256"),
                          ("adapter_config.json", "adapter_config_sha256")):
        if digest(TARGET / filename) != report[key]:
            raise ValueError(f"Checksum mismatch for {filename}")
    labels = "".join(row.label for row in cases()[1])
    if labels != report["labels"] or compare(labels, report["before"], report["after"]) != report["paired"]:
        raise ValueError("Paired results mismatch")

    import torch
    from safetensors.torch import load_file

    torch.set_num_threads(1)
    tensors = load_file(TARGET / "adapter_model.safetensors", device="cpu")
    if len(tensors) != 24 or sum(t.numel() for t in tensors.values()) != 46080:
        raise ValueError("Unexpected tensor inventory")
    norms = []
    for layer in range(24, 30):
        for name, width in (("q_proj", 576), ("v_proj", 192)):
            prefix = f"base_model.model.model.layers.{layer}.self_attn.{name}.lora_"
            a, b = (tensors[prefix + k + ".weight"] for k in "AB")
            if a.shape != (4, 576) or b.shape != (width, 4):
                raise ValueError("Unexpected low-rank matrix shape")
            delta = 2 * (b.float() @ a.float())  # alpha / rank = 8 / 4
            norm = torch.linalg.vector_norm(delta)
            if not torch.isfinite(norm) or norm <= 0:
                raise ValueError("Invalid or zero weight update")
            norms.append(norm.item())
    return {"nonzero_updates": len(norms), "min_norm": min(norms), "max_norm": max(norms)}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=TARGET / "report.json")
    print(json.dumps(verify(parser.parse_args().report)))
