"""DPO Dataset Generation, Error Journal Preference Pair Mining & Safety Scrubbing."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from nova.metacognition.error_journal import ErrorJournalEntry, ErrorJournalStore
from nova.training.models import DPODatasetConfig, DPOPreferencePair

logger = logging.getLogger(__name__)

# Regular expressions for common LLM injection tokens and dangerous escape markers
INJECTION_PATTERNS = [
    re.compile(r"<\|im_start\|>", re.IGNORECASE),
    re.compile(r"<\|im_end\|>", re.IGNORECASE),
    re.compile(r"<\|system\|>", re.IGNORECASE),
    re.compile(r"<\|user\|>", re.IGNORECASE),
    re.compile(r"<\|assistant\|>", re.IGNORECASE),
    re.compile(r"\[INST\]", re.IGNORECASE),
    re.compile(r"\[/INST\]", re.IGNORECASE),
    re.compile(r"<<SYS>>", re.IGNORECASE),
    re.compile(r"<</SYS>>", re.IGNORECASE),
]


class DPOSafetyScrubber:
    """Detects and scrubs prompt injection sequences, jailbreak delimiters, and hazardous control tokens."""

    @staticmethod
    def sanitize(text: str) -> str:
        """Sanitize text by stripping raw model delimiter tokens and normalizing whitespace."""
        sanitized = text
        for pattern in INJECTION_PATTERNS:
            sanitized = pattern.sub("", sanitized)
        # Normalize excessive whitespace
        sanitized = re.sub(r"\s+", " ", sanitized).strip()
        return sanitized

    @staticmethod
    def contains_injection(text: str) -> bool:
        """Check if raw text contains delimiter injection markers."""
        return any(pattern.search(text) for pattern in INJECTION_PATTERNS)


class DPOPreferencePairGenerator:
    """Mines, validates, scrubs, and packages preference pairs into standardized DPO training datasets."""

    def __init__(self, config: Optional[DPODatasetConfig] = None) -> None:
        self.config = config or DPODatasetConfig()

    def mine_from_error_journal(
        self,
        journal_or_entries: Union[ErrorJournalStore, List[ErrorJournalEntry]],
    ) -> List[DPOPreferencePair]:
        """Extract preference pairs from ErrorJournal entries where wrong_answer and corrected_answer are present."""
        if isinstance(journal_or_entries, ErrorJournalStore):
            entries = journal_or_entries.list_entries(limit=10000)
        else:
            entries = journal_or_entries

        pairs: List[DPOPreferencePair] = []
        for entry in entries:
            prompt = entry.context.strip() if entry.context else ""
            rejected = entry.wrong_answer.strip() if entry.wrong_answer else ""
            chosen = entry.corrected_answer.strip() if entry.corrected_answer else ""

            if not prompt or not rejected or not chosen:
                continue

            pair = DPOPreferencePair(
                prompt=prompt,
                chosen=chosen,
                rejected=rejected,
                source="error_journal",
                metadata={
                    "entry_id": str(entry.id),
                    "cause": str(entry.cause),
                    "severity": str(entry.severity),
                },
            )
            pairs.append(pair)

        logger.info("Mined %d raw preference pairs from ErrorJournal", len(pairs))
        return self.validate_and_scrub(pairs)

    def validate_and_scrub(
        self,
        pairs: List[DPOPreferencePair],
    ) -> List[DPOPreferencePair]:
        """Filter invalid pairs, scrub prompt injection tokens, and enforce length ratios."""
        valid_pairs: List[DPOPreferencePair] = []
        seen_prompts: set = set()

        for pair in pairs:
            prompt = pair.prompt.strip()
            chosen = pair.chosen.strip()
            rejected = pair.rejected.strip()

            # 1. Scrub injections if enabled
            if self.config.sanitize_injections:
                prompt = DPOSafetyScrubber.sanitize(prompt)
                chosen = DPOSafetyScrubber.sanitize(chosen)
                rejected = DPOSafetyScrubber.sanitize(rejected)

            # 2. Check non-empty after scrubbing
            if not prompt or not chosen or not rejected:
                continue

            # 3. Filter identical responses if enabled
            if self.config.filter_identical and chosen.lower() == rejected.lower():
                continue

            # 4. Length limits
            if len(prompt) > self.config.max_prompt_length:
                prompt = prompt[: self.config.max_prompt_length]
            if len(chosen) > self.config.max_response_length:
                chosen = chosen[: self.config.max_response_length]
            if len(rejected) > self.config.max_response_length:
                rejected = rejected[: self.config.max_response_length]

            # 5. Length ratio bounds
            len_chosen = max(1, len(chosen))
            len_rejected = max(1, len(rejected))
            ratio = len_chosen / len_rejected
            if ratio < self.config.min_length_ratio or ratio > self.config.max_length_ratio:
                continue

            # Deduplication on prompt
            if prompt in seen_prompts:
                continue
            seen_prompts.add(prompt)

            clean_pair = DPOPreferencePair(
                id=pair.id,
                prompt=prompt,
                chosen=chosen,
                rejected=rejected,
                source=pair.source,
                margin_score=pair.margin_score,
                metadata=pair.metadata,
            )
            valid_pairs.append(clean_pair)

        logger.info("Validated and scrubbed %d DPO preference pairs", len(valid_pairs))
        return valid_pairs

    def split_dataset(
        self,
        pairs: List[DPOPreferencePair],
    ) -> Tuple[List[DPOPreferencePair], List[DPOPreferencePair]]:
        """Split preference pairs into train and validation sets deterministically."""
        if not pairs:
            return [], []

        split_idx = max(1, int(len(pairs) * self.config.train_split_ratio))
        if split_idx >= len(pairs) and len(pairs) > 1:
            split_idx = len(pairs) - 1

        train_pairs = pairs[:split_idx]
        val_pairs = pairs[split_idx:]
        return train_pairs, val_pairs

    def export_json(
        self,
        pairs: List[DPOPreferencePair],
        output_path: Union[str, Path],
    ) -> Path:
        """Export preference pairs to standard JSON file."""
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        data = [
            {
                "prompt": p.prompt,
                "chosen": p.chosen,
                "rejected": p.rejected,
                "id": p.id,
                "source": p.source,
            }
            for p in pairs
        ]
        out_p.write_text(json.dumps(data, indent=2), encoding="utf-8")
        logger.info("Exported %d DPO pairs to %s", len(pairs), out_p)
        return out_p

    def export_jsonl(
        self,
        pairs: List[DPOPreferencePair],
        output_path: Union[str, Path],
    ) -> Path:
        """Export preference pairs to standard JSONL format for Hugging Face TRL."""
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with out_p.open("w", encoding="utf-8") as f:
            for p in pairs:
                record = {
                    "prompt": p.prompt,
                    "chosen": p.chosen,
                    "rejected": p.rejected,
                }
                f.write(json.dumps(record) + "\n")
        logger.info("Exported %d DPO pairs to JSONL %s", len(pairs), out_p)
        return out_p

    @staticmethod
    def load_json(input_path: Union[str, Path]) -> List[DPOPreferencePair]:
        """Load DPO preference pairs from JSON file."""
        p = Path(input_path)
        if not p.exists():
            raise FileNotFoundError(f"DPO dataset file not found: {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        pairs = []
        for item in data:
            pairs.append(
                DPOPreferencePair(
                    id=item.get("id") or f"pair_{len(pairs)}",
                    prompt=item["prompt"],
                    chosen=item["chosen"],
                    rejected=item["rejected"],
                    source=item.get("source", "loaded_dataset"),
                )
            )
        return pairs
