"""Web Dataset Curator, Deduplicator & Mixture Governor.

Assembles, filters, deduplicates, and balances synthetic web instruction samples
alongside organic user memories under cryptographic manifest governance.
"""

from __future__ import annotations

from datetime import datetime, timezone
import enum
import hashlib
import json
import math
from pathlib import Path
import random
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

from pydantic import BaseModel, ConfigDict, Field

from nova.training.candidate_collector import CandidateSample
from nova.training.synthesis import QAPair


# ============================================================================
# Schemas and Manifest Data Contracts
# ============================================================================

class WebSampleSource(str, enum.Enum):
    """Source classification of a curated dataset sample."""
    WEB_SYNTHETIC = "web_synthetic"
    ORGANIC_MEMORY = "organic_memory"


class CuratedWebSample(BaseModel):
    """Normalized, type-safe training sample container for fine-tuning mixtures."""
    model_config = ConfigDict(extra="forbid")

    sample_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    prompt: str = Field(..., min_length=2)
    completion: str = Field(..., min_length=2)
    chatml_text: str = Field(default="")
    source_type: WebSampleSource = Field(default=WebSampleSource.WEB_SYNTHETIC)
    domain: str = Field(default="general")
    entropy_score: float = Field(default=0.0, ge=0.0)
    token_count: int = Field(default=0, ge=0)
    content_hash: str = Field(default="")
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        if not self.chatml_text and self.prompt and self.completion:
            self.chatml_text = (
                f"<|im_start|>user\n{self.prompt.strip()}<|im_end|>\n"
                f"<|im_start|>assistant\n{self.completion.strip()}<|im_end|>"
            )
        if not self.content_hash:
            payload = f"{self.prompt.strip()}\n{self.completion.strip()}"
            self.content_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        if not self.token_count:
            self.token_count = max(1, int(len((self.prompt + " " + self.completion).split()) * 1.3))

    @classmethod
    def from_qa_pair(cls, pair: QAPair, domain: str = "web_knowledge") -> CuratedWebSample:
        """Construct CuratedWebSample from synthesized QAPair."""
        return cls(
            prompt=pair.question,
            completion=pair.answer,
            chatml_text=pair.chatml_text,
            source_type=WebSampleSource.WEB_SYNTHETIC,
            domain=domain,
            metadata={
                "pair_id": pair.pair_id,
                "chunk_id": pair.chunk_id,
                "source_url": pair.source_url,
                "perspective": pair.perspective.value if hasattr(pair.perspective, "value") else str(pair.perspective),
                "factual_score": pair.factual_score,
            },
        )

    @classmethod
    def from_candidate_sample(cls, sample: CandidateSample) -> CuratedWebSample:
        """Construct CuratedWebSample from existing CandidateSample (e.g. memory)."""
        src = WebSampleSource.WEB_SYNTHETIC if sample.is_synthetic else WebSampleSource.ORGANIC_MEMORY
        return cls(
            prompt=sample.input_text,
            completion=sample.target_text,
            source_type=src,
            domain=sample.domain,
            metadata={"candidate_id": str(sample.candidate_id), "source_type": sample.source.value},
        )


class WebCuratorConfig(BaseModel):
    """Configuration parameters for web dataset curation, deduplication, and governance."""
    min_tokens: int = Field(default=8, ge=2, description="Minimum tokens per sample")
    max_tokens: int = Field(default=2048, ge=50, description="Maximum tokens per sample")
    min_entropy: float = Field(default=2.2, ge=0.0, description="Minimum Shannon entropy threshold")
    dedup_similarity_threshold: float = Field(default=0.85, ge=0.0, le=1.0)
    max_web_ratio: float = Field(
        default=0.40, ge=0.0, le=1.0, description="Hard cap on proportion of web-derived synthetic samples"
    )
    train_ratio: float = Field(default=0.80, ge=0.0, le=1.0)
    val_ratio: float = Field(default=0.10, ge=0.0, le=1.0)
    test_ratio: float = Field(default=0.10, ge=0.0, le=1.0)
    seed: int = Field(default=42)
    version: str = Field(default="1.0.0")


class WebDatasetManifest(BaseModel):
    """Cryptographic manifest documenting curated web training dataset provenance."""
    model_config = ConfigDict(extra="forbid")

    manifest_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    version: str = Field(default="1.0.0")
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    seed: int = Field(default=42)
    total_samples: int = Field(default=0, ge=0)
    split_counts: Dict[str, int] = Field(default_factory=dict)
    web_synthetic_count: int = Field(default=0, ge=0)
    organic_memory_count: int = Field(default=0, ge=0)
    web_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    domain_distribution: Dict[str, int] = Field(default_factory=dict)
    split_hashes: Dict[str, List[str]] = Field(default_factory=dict)
    dataset_checksum: str = Field(default="")
    is_protected: Dict[str, bool] = Field(
        default_factory=lambda: {"train": False, "validation": True, "test": True}
    )


class CuratedWebDataset(BaseModel):
    """Encapsulated container for partitioned, curated web dataset and cryptographic manifest."""
    model_config = ConfigDict(extra="forbid")

    dataset_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    train: List[CuratedWebSample] = Field(default_factory=list)
    validation: List[CuratedWebSample] = Field(default_factory=list)
    test: List[CuratedWebSample] = Field(default_factory=list)
    manifest: WebDatasetManifest = Field(default_factory=WebDatasetManifest)

    def save_to_json(self, filepath: Path | str) -> Path:
        """Serialize dataset and manifest to structured JSON file."""
        target = Path(filepath)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = self.model_dump_json(indent=2)
        target.write_text(payload, encoding="utf-8")
        return target

    @classmethod
    def load_from_json(cls, filepath: Path | str) -> CuratedWebDataset:
        """Load and validate dataset from JSON file."""
        target = Path(filepath)
        data = json.loads(target.read_text(encoding="utf-8"))
        return cls.model_validate(data)


# ============================================================================
# Web Dataset Curator Implementation
# ============================================================================

class WebDatasetCurator:
    """Curates, filters, deduplicates, and mixture-governs web and memory training samples."""

    def __init__(self, config: Optional[WebCuratorConfig] = None) -> None:
        self.config = config or WebCuratorConfig()

    @staticmethod
    def calculate_shannon_entropy(text: str) -> float:
        """Compute character Shannon entropy of a string."""
        if not text:
            return 0.0
        counts: Dict[str, int] = {}
        for char in text:
            counts[char] = counts.get(char, 0) + 1
        entropy = 0.0
        total = len(text)
        for count in counts.values():
            prob = count / total
            entropy -= prob * math.log2(prob)
        return entropy

    @staticmethod
    def _extract_ngrams(text: str, n: int = 3) -> Set[str]:
        cleaned = re.sub(r"\s+", " ", text.lower().strip())
        if len(cleaned) < n:
            return {cleaned} if cleaned else set()
        return {cleaned[i : i + n] for i in range(len(cleaned) - n + 1)}

    def compute_similarity(self, sample_a: CuratedWebSample, sample_b: CuratedWebSample) -> float:
        """Compute Jaccard similarity across prompt and completion texts."""
        text_a = f"{sample_a.prompt} {sample_a.completion}"
        text_b = f"{sample_b.prompt} {sample_b.completion}"

        if text_a.strip().lower() == text_b.strip().lower():
            return 1.0

        ngrams_a = self._extract_ngrams(text_a)
        ngrams_b = self._extract_ngrams(text_b)

        if not ngrams_a or not ngrams_b:
            return 0.0

        intersection = len(ngrams_a & ngrams_b)
        union = len(ngrams_a | ngrams_b)
        return intersection / union if union > 0 else 0.0

    def filter_quality_and_entropy(self, samples: List[CuratedWebSample]) -> List[CuratedWebSample]:
        """Filter out low-entropy (repetitive) or out-of-bound token length samples."""
        passed: List[CuratedWebSample] = []
        for s in samples:
            full_text = f"{s.prompt}\n{s.completion}"
            entropy = self.calculate_shannon_entropy(full_text)
            s.entropy_score = round(entropy, 3)

            if s.token_count < self.config.min_tokens or s.token_count > self.config.max_tokens:
                continue
            if entropy < self.config.min_entropy:
                continue

            passed.append(s)
        return passed

    def deduplicate(self, samples: List[CuratedWebSample]) -> Tuple[List[CuratedWebSample], List[CuratedWebSample]]:
        """Deduplicate samples based on hash identity and n-gram Jaccard similarity."""
        retained: List[CuratedWebSample] = []
        duplicates: List[CuratedWebSample] = []
        seen_hashes: Set[str] = set()

        for s in samples:
            if s.content_hash in seen_hashes:
                duplicates.append(s)
                continue

            is_near_dup = False
            for existing in retained:
                if self.compute_similarity(s, existing) >= self.config.dedup_similarity_threshold:
                    is_near_dup = True
                    duplicates.append(s)
                    break

            if not is_near_dup:
                retained.append(s)
                seen_hashes.add(s.content_hash)

        return retained, duplicates

    def govern_mixture(
        self,
        web_samples: List[CuratedWebSample],
        memory_samples: List[CuratedWebSample],
    ) -> Tuple[List[CuratedWebSample], Dict[str, Any]]:
        """Balance web synthetic samples against organic memories according to max_web_ratio cap."""
        n_organic = len(memory_samples)
        n_web = len(web_samples)

        # If zero organic memories exist, allow up to all web samples or adhere to cap
        if n_organic == 0:
            governed = list(web_samples)
            report = {
                "total_input": n_web,
                "total_output": len(governed),
                "web_count": len(governed),
                "memory_count": 0,
                "web_pruned": 0,
                "web_ratio": 1.0 if governed else 0.0,
                "cap_enforced": False,
            }
            return governed, report

        # Formula: W / (O + W) <= max_web_ratio (e.g. 0.40)
        # W * (1 - R) <= O * R  ==>  W <= O * R / (1 - R)
        max_allowed_web = int(n_organic * self.config.max_web_ratio / (1.0 - self.config.max_web_ratio))

        pruned_web = 0
        retained_web = list(web_samples)
        if n_web > max_allowed_web:
            pruned_web = n_web - max_allowed_web
            retained_web = retained_web[:max_allowed_web]

        governed = memory_samples + retained_web
        web_ratio = len(retained_web) / len(governed) if governed else 0.0

        domain_counts: Dict[str, int] = {}
        for s in governed:
            domain_counts[s.domain] = domain_counts.get(s.domain, 0) + 1

        report = {
            "total_input": n_web + n_organic,
            "total_output": len(governed),
            "web_count": len(retained_web),
            "memory_count": n_organic,
            "web_pruned": pruned_web,
            "web_ratio": round(web_ratio, 4),
            "cap_enforced": pruned_web > 0,
            "domain_distribution": domain_counts,
        }
        return governed, report

    def curate(
        self,
        web_samples: List[CuratedWebSample],
        memory_samples: Optional[List[CuratedWebSample]] = None,
    ) -> CuratedWebDataset:
        """Curate, deduplicate, govern mixture, and deterministically partition the dataset."""
        memories = memory_samples or []

        # Step 1: Quality and entropy filtering
        clean_web = self.filter_quality_and_entropy(web_samples)
        clean_memories = self.filter_quality_and_entropy(memories)

        # Step 2: Deduplication
        dedup_web, _ = self.deduplicate(clean_web)
        dedup_memories, _ = self.deduplicate(clean_memories)

        # Step 3: Mixture governance
        governed_samples, gov_report = self.govern_mixture(dedup_web, dedup_memories)

        # Step 4: Deterministic splitting
        rng = random.Random(self.config.seed)
        shuffled = list(governed_samples)
        rng.shuffle(shuffled)

        n_total = len(shuffled)
        n_train = int(n_total * self.config.train_ratio)
        n_val = int(n_total * self.config.val_ratio)

        train_samples = shuffled[:n_train]
        val_samples = shuffled[n_train : n_train + n_val]
        test_samples = shuffled[n_train + n_val :]

        # Step 5: Compute split hashes and composite checksum
        split_hashes = {
            "train": [s.content_hash for s in train_samples],
            "validation": [s.content_hash for s in val_samples],
            "test": [s.content_hash for s in test_samples],
        }

        hasher = hashlib.sha256()
        for split_name in ["train", "validation", "test"]:
            for h in split_hashes.get(split_name, []):
                hasher.update(h.encode("utf-8"))
        checksum = hasher.hexdigest()

        web_count = sum(1 for s in governed_samples if s.source_type == WebSampleSource.WEB_SYNTHETIC)
        mem_count = sum(1 for s in governed_samples if s.source_type == WebSampleSource.ORGANIC_MEMORY)
        web_ratio = web_count / n_total if n_total > 0 else 0.0

        manifest = WebDatasetManifest(
            version=self.config.version,
            seed=self.config.seed,
            total_samples=n_total,
            split_counts={
                "train": len(train_samples),
                "validation": len(val_samples),
                "test": len(test_samples),
            },
            web_synthetic_count=web_count,
            organic_memory_count=mem_count,
            web_ratio=round(web_ratio, 4),
            domain_distribution=gov_report.get("domain_distribution", {}),
            split_hashes=split_hashes,
            dataset_checksum=checksum,
        )

        return CuratedWebDataset(
            train=train_samples,
            validation=val_samples,
            test=test_samples,
            manifest=manifest,
        )
