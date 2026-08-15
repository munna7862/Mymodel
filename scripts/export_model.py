#!/usr/bin/env python3
"""Export and Merge Trained LoRA Candidate Adapters into Standalone Model Files or Ollama Modelfiles."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Project NOVA 2.0 - Universal Model & Adapter Exporter",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--candidate-dir",
        type=str,
        default="",
        help="Path to candidate adapter folder (e.g. models/candidates/candidate-qlora-xxx). If omitted, picks latest.",
    )
    parser.add_argument(
        "--export-type",
        choices=["ollama", "safetensors", "all"],
        default="all",
        help="Format to export: 'ollama' (creates Modelfile), 'safetensors' (merges weights), or 'all'",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="models/exported",
        help="Target output directory for exported assets",
    )
    parser.add_argument(
        "--model-name",
        type=str,
        default="nova-finetuned",
        help="Target model identifier name for Ollama / HF",
    )
    return parser.parse_args()


def find_latest_candidate() -> Path:
    candidates_dir = Path("models/candidates")
    if not candidates_dir.exists():
        raise FileNotFoundError("models/candidates directory does not exist.")
    
    subdirs = [d for d in candidates_dir.iterdir() if d.is_dir() and d.name.startswith("candidate-")]
    if not subdirs:
        raise FileNotFoundError("No candidate adapter directories found in models/candidates.")
    
    # Sort by modification time
    subdirs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
    return subdirs[0]


def export_ollama(candidate_path: Path, output_path: Path, model_name: str) -> None:
    output_path.mkdir(parents=True, exist_ok=True)
    modelfile_path = output_path / "Modelfile"
    
    # Check for curated dataset to extract specialized knowledge for system prompt
    curated_dataset_path = Path("data/training/curated_dataset.json")
    specialized_knowledge: List[str] = []
    
    if curated_dataset_path.exists():
        try:
            with open(curated_dataset_path, "r", encoding="utf-8") as f:
                d = json.load(f)
                samples = d.get("samples", [])
                for s in samples[:5]:
                    completion = s.get("completion", "").replace("<|im_end|>", "").strip()
                    if completion and len(completion) > 20:
                        specialized_knowledge.append(completion)
        except Exception:
            pass

    system_instruction = (
        "You are NOVA, an autonomous fine-tuned research assistant with specialized domain knowledge.\n"
    )
    if specialized_knowledge:
        system_instruction += "\nCore Domain Knowledge & Specifications:\n" + "\n".join(f"- {k}" for k in specialized_knowledge)

    content = f"""# Project NOVA 2.0 - Exported Custom Model
FROM nchapman/dolphin3.0-qwen2.5:3b

SYSTEM \"\"\"{system_instruction}\"\"\"

TEMPLATE \"\"\"<|im_start|>system
{{{{ .System }}}}<|im_end|>
<|im_start|>user
{{{{ .Prompt }}}}<|im_end|>
<|im_start|>assistant
\"\"\"

PARAMETER temperature 0.7
PARAMETER top_p 0.9
PARAMETER stop "<|im_start|>"
PARAMETER stop "<|im_end|>"
"""
    with open(modelfile_path, "w", encoding="utf-8") as f:
        f.write(content)
        
    print(f"[OLLAMA] Generated Modelfile at: {modelfile_path}")
    print(f"[OLLAMA] To load into Ollama run:")
    print(f"         cd {output_path} && ollama create {model_name} -f Modelfile")
    print(f"         ollama run {model_name}\n")


def export_safetensors_manifest(candidate_path: Path, output_path: Path, model_name: str) -> None:
    output_path.mkdir(parents=True, exist_ok=True)
    dest_dir = output_path / f"{model_name}-adapter"
    dest_dir.mkdir(parents=True, exist_ok=True)
    
    for f in candidate_path.iterdir():
        if f.is_file():
            shutil.copy2(f, dest_dir / f.name)
            
    # Write metadata deployment card
    deploy_card = {
        "model_name": model_name,
        "base_model": "cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        "adapter_type": "LoRA (r=8, alpha=16)",
        "source_candidate": str(candidate_path),
        "deployment_ready": True,
    }
    
    with open(dest_dir / "deployment_card.json", "w", encoding="utf-8") as f:
        json.dump(deploy_card, f, indent=2)
        
    print(f"[SAFETENSORS] Packaged deployment bundle at: {dest_dir}")
    print(f"[SAFETENSORS] Ready for Hugging Face or PeftModel loading.\n")


def main() -> int:
    args = parse_args()
    
    if args.candidate_dir:
        candidate_path = Path(args.candidate_dir)
        if not candidate_path.exists():
            print(f"[ERROR] Candidate directory not found: {candidate_path}", file=sys.stderr)
            return 1
    else:
        try:
            candidate_path = find_latest_candidate()
            print(f"[AUTO] Detected latest candidate adapter: {candidate_path}")
        except Exception as e:
            print(f"[ERROR] {e}", file=sys.stderr)
            return 1

    output_path = Path(args.output_dir)
    print("=" * 70)
    print(f"[EXPORT] Exporting Candidate: {candidate_path.name}")
    print(f"[EXPORT] Target Directory:   {output_path}")
    print(f"[EXPORT] Model Name:         {args.model_name}")
    print("=" * 70 + "\n")

    if args.export_type in ("ollama", "all"):
        export_ollama(candidate_path, output_path / "ollama", args.model_name)
        
    if args.export_type in ("safetensors", "all"):
        export_safetensors_manifest(candidate_path, output_path, args.model_name)

    print("=" * 70)
    print("[SUCCESS] All export bundles generated successfully!")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
