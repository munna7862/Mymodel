"""Independently inspect the saved rank-eight matrices on CPU."""
from __future__ import annotations

import json
from pathlib import Path

from .pilot import digest
from .learn import OUTPUT


def verify(report_path: Path) -> dict[str, dict]:
    from safetensors.torch import load_file
    import torch

    torch.set_num_threads(1)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    results = {}
    for name, depth in (("upper", 12), ("all", 30)):
        path = OUTPUT / name / "adapter_model.safetensors"
        checksum = digest(path)
        if name == report["selected"] and checksum != report["weights_sha256"]:
            raise ValueError("Selected adapter hash mismatch")
        tensors = load_file(path, device="cpu")
        if len(tensors) != 4 * depth:
            raise ValueError("Unexpected tensor count")
        norms = []
        for layer in range(30-depth, 30):
            for projection, width in (("q_proj", 576), ("v_proj", 192)):
                prefix = f"base_model.model.model.layers.{layer}.self_attn.{projection}.lora_"
                a, b = (tensors[prefix + k + ".weight"] for k in "AB")
                if a.shape != (8, 576) or b.shape != (width, 8):
                    raise ValueError("Invalid adapter shape")
                norm = torch.linalg.vector_norm(2 * (b.float() @ a.float()))
                if not torch.isfinite(norm) or norm <= 0:
                    raise ValueError("Invalid effective update")
                norms.append(norm.item())
        results[name] = {"sha256": checksum, "updates": len(norms),
                         "min_norm": min(norms), "max_norm": max(norms)}
    if report["selected"] not in results:
        raise ValueError("Unknown candidate")
    return results


if __name__ == "__main__":
    print(json.dumps(verify(OUTPUT / "report.json"), indent=2))
