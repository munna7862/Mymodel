#!/usr/bin/env python3
"""
Sprint 13: 4-bit QLoRA Training Pipeline CLI Runner.
Trains candidate LoRA adapters within RTX 3050 6GB envelope and registers them in CandidateAdapterRegistry.
Enforces strict model boundaries and champion immutability.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Add src to pythonpath
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from nova.training.adapter_registry import CandidateAdapterRegistry, ChampionImmutabilityError
from nova.training.qlora import (
    ModelBoundaryError,
    QLoRAConfig,
    QLoRATrainer,
    TrainingStepTelemetry,
    VRAMBudgetExceededError,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Nova 4-bit QLoRA Training Runner (RTX 3050 6GB Guardrails)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--dataset-path",
        type=str,
        default="",
        help="Path to curated dataset JSON or manifest. If empty, synthetic smoke dataset is generated.",
    )
    parser.add_argument(
        "--candidate-id",
        type=str,
        default="",
        help="Unique candidate identifier. If omitted, a timestamped ID is generated.",
    )
    parser.add_argument(
        "--base-model",
        type=str,
        default="cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        help="Base Hugging Face model repository or local safetensors directory path.",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="models/candidates",
        help="Output candidate directory (strictly inside models/candidates).",
    )
    parser.add_argument("--max-steps", type=int, default=50, help="Total training steps to execute.")
    parser.add_argument("--micro-batch-size", type=int, default=1, help="Micro-batch size per step.")
    parser.add_argument("--grad-accum", type=int, default=8, help="Gradient accumulation steps.")
    parser.add_argument("--seq-len", type=int, default=1024, help="Maximum sequence length.")
    parser.add_argument("--lora-r", type=int, default=8, help="LoRA rank dimension.")
    parser.add_argument("--lora-alpha", type=int, default=16, help="LoRA scaling alpha.")
    parser.add_argument("--lora-dropout", type=float, default=0.05, help="LoRA dropout rate.")
    parser.add_argument("--learning-rate", type=float, default=2e-4, help="Peak AdamW learning rate.")
    parser.add_argument("--resume-from-checkpoint", type=str, default="", help="Path to checkpoint directory to resume.")
    parser.add_argument("--dry-run", action="store_true", help="Perform pre-flight budget and boundary checks without training.")
    parser.add_argument("--smoke-samples", type=int, default=50, help="Number of samples for smoke run if dataset-path empty.")

    return parser.parse_args()


def generate_synthetic_smoke_dataset(num_samples: int = 50) -> List[Dict[str, Any]]:
    """Generate high-quality synthetic samples for smoke testing the pipeline."""
    samples = []
    for i in range(1, num_samples + 1):
        samples.append({
            "sample_id": f"smoke-sample-{i:03d}",
            "prompt": f"<|im_start|>system\nYou are Nova, an autonomous cognitive AI.<|im_end|>\n<|im_start|>user\nVerify mathematical deduction step {i}.<|im_end|>\n<|im_start|>assistant\n",
            "completion": f"Deduction {i}: The hypothesis is consistent with empirical evidence and verified with certainty.<|im_end|>",
            "source_type": "USER_CORRECTION" if i % 2 == 0 else "MODEL_OUTPUT",
            "is_simulation": False,
        })
    return samples


def load_dataset_samples(dataset_path: str, smoke_samples_count: int = 50) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Load dataset samples from file or fallback to smoke dataset."""
    if not dataset_path:
        return generate_synthetic_smoke_dataset(smoke_samples_count), "synthetic_smoke_hash_sha256"

    path = Path(dataset_path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset path does not exist: {dataset_path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, list):
        return data, None
    elif isinstance(data, dict):
        if "samples" in data:
            return data["samples"], data.get("dataset_hash")
        elif "train" in data and isinstance(data["train"], list):
            return data["train"], data.get("manifest", {}).get("dataset_hash")
    
    raise ValueError(f"Unrecognized dataset JSON format in {dataset_path}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    args = parse_args()

    print("=" * 75)
    print("[INIT] Nova 4-bit QLoRA Training Runner")
    print("=" * 75)

    # 1. Initialize Configuration with validation
    try:
        config = QLoRAConfig(
            base_model_name_or_path=args.base_model,
            lora_r=args.lora_r,
            lora_alpha=args.lora_alpha,
            lora_dropout=args.lora_dropout,
            micro_batch_size=args.micro_batch_size,
            gradient_accumulation_steps=args.grad_accum,
            max_seq_length=args.seq_len,
            learning_rate=args.learning_rate,
            max_steps=args.max_steps,
        )
    except ModelBoundaryError as e:
        print(f"[FATAL] Model Boundary Error: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"[FATAL] Invalid Configuration: {e}", file=sys.stderr)
        return 1

    candidate_id = args.candidate_id or f"candidate-qlora-{int(time.time())}"
    print(f"[CONFIG] Candidate ID:     {candidate_id}")
    print(f"[CONFIG] Base Model:       {config.base_model_name_or_path}")
    print(f"[CONFIG] Quantization:     4-bit {config.quantization_type} (Double Quant: {config.use_double_quant})")
    print(f"[CONFIG] LoRA Rank/Alpha:  r={config.lora_r}, alpha={config.lora_alpha}, dropout={config.lora_dropout}")
    print(f"[CONFIG] Target Modules:   {', '.join(config.target_modules)}")
    print(f"[CONFIG] Batch / SeqLen:   micro_batch={config.micro_batch_size}, grad_accum={config.gradient_accumulation_steps}, max_seq={config.max_seq_length}")
    print(f"[CONFIG] Max Steps / LR:   steps={config.max_steps}, lr={config.learning_rate}")
    print("-" * 75)

    # 2. Initialize Trainer and Registry
    try:
        trainer = QLoRATrainer(
            config=config,
            output_dir=args.output_dir,
            candidate_id=candidate_id,
        )
        registry = CandidateAdapterRegistry(base_dir=args.output_dir)
    except ChampionImmutabilityError as e:
        print(f"[FATAL] Champion Immutability Violation: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"[FATAL] Trainer Initialization Error: {e}", file=sys.stderr)
        return 1

    # 3. Pre-flight Hardware & VRAM Check
    try:
        preflight = trainer.validate_hardware_and_budget()
        print(f"[PREFLIGHT] Estimated VRAM: {preflight['estimated_vram_gb']} GB / Safety Ceiling: {preflight['max_vram_gb']} GB -> {preflight['status']}")
    except VRAMBudgetExceededError as e:
        print(f"[FATAL] VRAM Safety Budget Exceeded: {e}", file=sys.stderr)
        return 1

    # 4. Load Dataset
    try:
        samples, dataset_hash = load_dataset_samples(args.dataset_path, smoke_samples_count=args.smoke_samples)
        print(f"[DATASET] Loaded {len(samples)} samples for training (Dataset Hash: {dataset_hash or 'computed'})")
    except Exception as e:
        print(f"[FATAL] Dataset Loading Failed: {e}", file=sys.stderr)
        return 1

    # 5. Handle Resume from Checkpoint if requested
    if args.resume_from_checkpoint:
        try:
            resumed_step = trainer.resume_from_checkpoint(args.resume_from_checkpoint)
            print(f"[RESUME] Successfully restored state from {args.resume_from_checkpoint} at step {resumed_step}")
        except Exception as e:
            print(f"[FATAL] Checkpoint Resume Failed: {e}", file=sys.stderr)
            return 1

    # 6. Dry Run Exit
    if args.dry_run:
        print("-" * 75)
        print("[DRY-RUN] Pre-flight verification PASSED cleanly. No training executed.")
        print("=" * 75)
        return 0

    # 7. Execute Training Loop
    print("-" * 75)
    print(f"[TRAIN] Starting training loop for {config.max_steps} steps...")
    
    def log_progress(telemetry: TrainingStepTelemetry) -> None:
        if telemetry.step == 1 or telemetry.step % config.logging_steps == 0 or telemetry.step == config.max_steps:
            print(
                f"[STEP {telemetry.step:03d}/{config.max_steps:03d}] "
                f"Loss: {telemetry.loss:.4f} | "
                f"LR: {telemetry.learning_rate:.2e} | "
                f"StepTime: {telemetry.step_time_ms:5.1f}ms | "
                f"VRAM: {telemetry.vram_snapshot.vram_allocated_mb:6.1f}MB | "
                f"GPU Temp: {telemetry.vram_snapshot.gpu_temp_c or 0:.1f}°C"
            )

    try:
        manifest = trainer.train(
            dataset_samples=samples,
            dataset_manifest_hash=dataset_hash,
            progress_callback=log_progress,
        )
    except VRAMBudgetExceededError as e:
        print(f"[FATAL] Training Aborted - VRAM Exceeded: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"[FATAL] Training Execution Failed: {e}", file=sys.stderr)
        return 1

    # 8. Register Candidate in Adapter Registry
    print("-" * 75)
    print("[REGISTRY] Registering candidate adapter in CandidateAdapterRegistry...")
    try:
        candidate_meta = registry.register_candidate(
            candidate_id=candidate_id,
            adapter_source_dir=trainer.candidate_dir,
            base_model_name_or_path=config.base_model_name_or_path,
            training_manifest=manifest.model_dump(),
            tags=["qlora", "4bit-nf4", "sprint-13"],
        )
        print(f"[REGISTRY] Registered successfully: {candidate_meta.candidate_id} ({candidate_meta.status.value})")
    except Exception as e:
        print(f"[FATAL] Registry registration failed: {e}", file=sys.stderr)
        return 1

    # 9. Verify Candidate Adapter Reload
    print("[VERIFY] Testing candidate adapter reload...")
    try:
        adapter_handle = registry.load_candidate_adapter(candidate_id=candidate_id)
        print(f"[VERIFY] Adapter reload PASSED. Ready for downstream evaluation: {adapter_handle['is_ready_for_eval']}")
    except Exception as e:
        print(f"[FATAL] Adapter reload failed: {e}", file=sys.stderr)
        return 1

    print("=" * 75)
    print(f"[SUCCESS] Training completed successfully!")
    print(f"          Candidate ID:     {candidate_id}")
    print(f"          Initial Loss:     {manifest.initial_loss}")
    print(f"          Final Loss:       {manifest.final_loss}")
    print(f"          Peak VRAM:        {manifest.peak_vram_mb} MB")
    print(f"          Total Time:       {manifest.total_training_time_sec}s")
    print(f"          Manifest SHA-256: {manifest.manifest_sha256}")
    print(f"          Candidate Dir:    {trainer.candidate_dir}")
    print("=" * 75)

    return 0


if __name__ == "__main__":
    sys.exit(main())
