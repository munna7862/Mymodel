#!/usr/bin/env python3
"""Dataset Curation CLI: Exports high-confidence memories & research missions to training dataset."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.training.candidate_collector import CandidateCollector
from nova.training.quality_gate import QualityGate


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Project NOVA 2.0 - Curate Fine-Tuning Dataset from Stored Memories",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default="data/memory/nova_memory.db",
        help="Path to SQLite memory database",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="data/training/curated_dataset.json",
        help="Output path for curated JSON dataset",
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=0.70,
        help="Minimum confidence threshold for inclusion",
    )
    return parser.parse_args()


async def curate_from_db(db_path: Path, output_path: Path, min_confidence: float) -> int:
    if not db_path.exists():
        print(f"[ERROR] Database file not found: {db_path}", file=sys.stderr)
        return 1

    print(f"[INIT] Connecting to SQLite memory store at: {db_path}")
    store = SQLiteMemoryStore(db_url=f"sqlite+aiosqlite:///{db_path}")
    await store.initialize()

    # Query all active memories
    memories = await store.query(min_confidence=min_confidence, limit=1000)
    await store.close()

    print(f"[FOUND] Retrieved {len(memories)} memory records with confidence >= {min_confidence}")

    samples: List[Dict[str, Any]] = []
    seen_prompts = set()
    collector = CandidateCollector()
    gate = QualityGate()
    seen_research = set()

    for mem in memories:
        content = mem.content.strip()
        if not content:
            continue

        # Never let a rejected or legacy research record fall through to generic export.
        if ("research" in (mem.source_type or "").lower() or "research" in mem.type.lower()
                or content.lower().startswith(("unverified research", "research mission:"))):
            candidate = collector.verified_research(mem)
            if candidate is None:
                continue
            approved = gate.evaluate(candidate).scrubbed_sample
            if approved is None or approved.compute_content_hash() in seen_research:
                continue
            seen_research.add(approved.compute_content_hash())
            samples.append({
                "prompt": f"<|im_start|>user\n{approved.input_text}<|im_end|>\n<|im_start|>assistant\n",
                "completion": f"{approved.target_text}<|im_end|>",
                "source_type": mem.source_type,
                "confidence": approved.confidence,
                "is_simulation": False,
            })
            continue

        # Format 1: Conversation turns ("User: ... \n Nova: ...")
        if "User:" in content and ("Nova:" in content or "Assistant:" in content):
            parts = re.split(r"\n(?:Nova|Assistant):\s*", content, maxsplit=1)
            if len(parts) == 2:
                prompt_text = parts[0].replace("User:", "").strip()
                target_text = parts[1].strip()
                if prompt_text and target_text and prompt_text.lower() not in seen_prompts:
                    seen_prompts.add(prompt_text.lower())
                    samples.append({
                        "prompt": f"<|im_start|>user\n{prompt_text}<|im_end|>\n<|im_start|>assistant\n",
                        "completion": f"{target_text}<|im_end|>",
                        "source_type": mem.type.value if hasattr(mem.type, "value") else str(mem.type),
                        "confidence": mem.confidence,
                        "is_simulation": mem.is_simulation,
                    })

        # Format 2: Other factual memories
        elif len(content) > 30 and "synthesize" not in content.lower():
            prompt_text = f"Recall verified knowledge regarding: {content[:60]}..."
            target_text = content
            if prompt_text.lower() not in seen_prompts:
                seen_prompts.add(prompt_text.lower())
                samples.append({
                    "prompt": f"<|im_start|>user\n{prompt_text}<|im_end|>\n<|im_start|>assistant\n",
                    "completion": f"{target_text}<|im_end|>",
                    "source_type": mem.type.value if hasattr(mem.type, "value") else str(mem.type),
                    "confidence": mem.confidence,
                    "is_simulation": mem.is_simulation,
                })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    dataset_hash = hashlib.sha256(json.dumps(samples, sort_keys=True).encode("utf-8")).hexdigest()

    dataset_payload = {
        "manifest": {
            "dataset_hash": dataset_hash,
            "total_samples": len(samples),
            "min_confidence": min_confidence,
            "source_db": str(db_path),
        },
        "samples": samples,
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(dataset_payload, f, indent=2)

    print(f"[SUCCESS] Curated {len(samples)} high-quality training pairs -> {output_path}")
    print(f"[DATASET] SHA-256 Hash: {dataset_hash}")
    return 0


def main() -> int:
    args = parse_args()
    return asyncio.run(curate_from_db(Path(args.db_path), Path(args.output), args.min_confidence))


if __name__ == "__main__":
    sys.exit(main())
