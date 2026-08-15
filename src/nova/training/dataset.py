"""Dataset deduplication, mixture governance, protected split isolation, and versioned manifests."""

from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import math
from pathlib import Path
import random
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from nova.training.candidate_collector import CandidateSample, EligibleSource
from nova.training.quality_gate import GateResult, QualityGate


class DatasetSplit(str, Enum):
    """Dataset partition splits."""

    TRAIN = "train"
    VALIDATION = "validation"
    TEST = "test"


class Deduplicator:
    """Near-duplicate and exact-duplicate detection engine based on character and token n-gram overlap."""

    def __init__(self, near_duplicate_threshold: float = 0.92, n_gram_size: int = 3) -> None:
        self.threshold = near_duplicate_threshold
        self.n_gram_size = n_gram_size

    @staticmethod
    def _normalize_text(text: str) -> str:
        """Normalize text for consistent comparison."""
        cleaned = re.sub(r"\s+", " ", text.lower().strip())
        return cleaned

    def _extract_ngrams(self, text: str) -> Set[str]:
        """Extract character n-grams from normalized text."""
        norm = self._normalize_text(text)
        if len(norm) < self.n_gram_size:
            return {norm} if norm else set()
        return {norm[i : i + self.n_gram_size] for i in range(len(norm) - self.n_gram_size + 1)}

    def compute_similarity(self, sample_a: CandidateSample, sample_b: CandidateSample) -> float:
        """Compute Jaccard similarity across combined input and target text."""
        text_a = f"{sample_a.input_text} {sample_a.target_text}"
        text_b = f"{sample_b.input_text} {sample_b.target_text}"

        if self._normalize_text(text_a) == self._normalize_text(text_b):
            return 1.0

        ngrams_a = self._extract_ngrams(text_a)
        ngrams_b = self._extract_ngrams(text_b)

        if not ngrams_a or not ngrams_b:
            return 0.0

        intersection = len(ngrams_a & ngrams_b)
        union = len(ngrams_a | ngrams_b)
        return intersection / union if union > 0 else 0.0

    def filter_duplicates(
        self, samples: List[CandidateSample]
    ) -> Tuple[List[CandidateSample], List[CandidateSample]]:
        """Filter out exact and near-duplicates exceeding the threshold.
        
        Returns:
            Tuple of (retained_samples, duplicate_samples)
        """
        retained: List[CandidateSample] = []
        duplicates: List[CandidateSample] = []

        for sample in samples:
            is_dup = False
            for existing in retained:
                sim = self.compute_similarity(sample, existing)
                if sim >= self.threshold:
                    is_dup = True
                    duplicates.append(sample)
                    break
            if not is_dup:
                retained.append(sample)

        return retained, duplicates


class MixtureGovernor:
    """Governs dataset mixture ratios and enforces global synthetic data hard caps."""

    def __init__(self, max_synthetic_ratio: float = 0.20) -> None:
        """Initialize governor.
        
        Args:
            max_synthetic_ratio: Maximum proportion of synthetic data allowed in final dataset (default 0.20 = 20%).
        """
        self.max_synthetic_ratio = max_synthetic_ratio

    def govern_mixture(
        self, samples: List[CandidateSample]
    ) -> Tuple[List[CandidateSample], Dict[str, Any]]:
        """Enforce global synthetic data hard cap (<= 20%) across the entire dataset.
        
        Returns:
            Tuple of (governed_samples, governance_report)
        """
        organic: List[CandidateSample] = []
        synthetic: List[CandidateSample] = []

        for s in samples:
            if s.is_synthetic:
                synthetic.append(s)
            else:
                organic.append(s)

        num_organic = len(organic)
        num_synthetic = len(synthetic)

        if num_organic == 0:
            # If zero organic samples exist, synthetic samples cannot form a valid training mixture
            governed = []
            report = {
                "total_input": len(samples),
                "total_output": 0,
                "organic_count": 0,
                "synthetic_count": 0,
                "synthetic_pruned": num_synthetic,
                "synthetic_ratio": 0.0,
                "cap_enforced": True,
            }
            return governed, report

        # For max_synthetic_ratio R (e.g. 0.20):
        # S / (O + S) <= R  ==>  S * (1 - R) <= O * R  ==>  S <= O * R / (1 - R)
        max_allowed_synthetic = int(num_organic * self.max_synthetic_ratio / (1.0 - self.max_synthetic_ratio))
        
        pruned_synthetic = 0
        if num_synthetic > max_allowed_synthetic:
            pruned_synthetic = num_synthetic - max_allowed_synthetic
            synthetic = synthetic[:max_allowed_synthetic]

        governed = organic + synthetic
        final_ratio = len(synthetic) / len(governed) if governed else 0.0

        # Compute domain breakdown
        domain_counts: Dict[str, int] = {}
        for s in governed:
            domain_counts[s.domain] = domain_counts.get(s.domain, 0) + 1

        report = {
            "total_input": len(samples),
            "total_output": len(governed),
            "organic_count": len(organic),
            "synthetic_count": len(synthetic),
            "synthetic_pruned": pruned_synthetic,
            "synthetic_ratio": round(final_ratio, 4),
            "cap_enforced": pruned_synthetic > 0,
            "domain_distribution": domain_counts,
        }

        return governed, report


class DatasetManifest(BaseModel):
    """Cryptographic, versioned manifest ensuring bit-exact dataset reproducibility."""

    model_config = ConfigDict(extra="forbid")

    manifest_id: UUID = Field(default_factory=uuid4, description="Unique identifier for manifest")
    version: str = Field(default="1.0.0", description="Dataset schema and content version")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when dataset was curated and sealed",
    )
    seed: int = Field(..., description="Random seed used for deterministic split partitioning")
    total_samples: int = Field(..., ge=0, description="Total sample count across all splits")
    split_counts: Dict[str, int] = Field(..., description="Sample count per split (train, validation, test)")
    synthetic_count: int = Field(..., ge=0, description="Count of synthetic samples in dataset")
    synthetic_ratio: float = Field(..., ge=0.0, le=1.0, description="Ratio of synthetic data to total dataset")
    domain_distribution: Dict[str, int] = Field(default_factory=dict, description="Count of samples per domain")
    sample_hashes: Dict[str, List[str]] = Field(..., description="Ordered list of SHA-256 hashes per split")
    dataset_checksum: str = Field(..., description="Composite SHA-256 checksum over all split hashes")
    is_protected: Dict[str, bool] = Field(
        default_factory=lambda: {"train": False, "validation": True, "test": True},
        description="Protected evaluation split flags preventing data leakage into training loops",
    )


class CuratedDataset(BaseModel):
    """Curated, partitioned, and protected training dataset container."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: UUID = Field(default_factory=uuid4, description="Unique dataset identifier")
    train: List[CandidateSample] = Field(default_factory=list, description="Training split samples")
    validation: List[CandidateSample] = Field(default_factory=list, description="Protected validation split samples")
    test: List[CandidateSample] = Field(default_factory=list, description="Protected test split samples")
    manifest: DatasetManifest = Field(..., description="Cryptographic dataset manifest")

    def get_training_samples(self) -> List[CandidateSample]:
        """Retrieve training samples exclusively.
        
        Protected validation and test samples are strictly isolated and cannot be returned here.
        """
        return list(self.train)

    def get_validation_samples(self) -> List[CandidateSample]:
        """Retrieve protected validation split samples."""
        return list(self.validation)

    def get_test_samples(self) -> List[CandidateSample]:
        """Retrieve protected test split samples."""
        return list(self.test)

    def save_manifest(self, filepath: Path | str) -> None:
        """Save dataset manifest as JSON."""
        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)
        manifest_json = self.manifest.model_dump_json(indent=2)
        p.write_text(manifest_json, encoding="utf-8")


class DatasetCurator:
    """End-to-end dataset curation orchestrator with privacy gate, deduplication, governance, and split protection."""

    def __init__(
        self,
        quality_gate: Optional[QualityGate] = None,
        deduplicator: Optional[Deduplicator] = None,
        mixture_governor: Optional[MixtureGovernor] = None,
    ) -> None:
        self.quality_gate = quality_gate or QualityGate()
        self.deduplicator = deduplicator or Deduplicator()
        self.mixture_governor = mixture_governor or MixtureGovernor()

    @staticmethod
    def _compute_composite_checksum(split_hashes: Dict[str, List[str]]) -> str:
        """Compute composite SHA-256 checksum over sorted split sample hashes."""
        hasher = hashlib.sha256()
        for split_name in ["train", "validation", "test"]:
            hashes = split_hashes.get(split_name, [])
            for h in hashes:
                hasher.update(h.encode("utf-8"))
        return hasher.hexdigest()

    def curate(
        self,
        candidates: List[CandidateSample],
        train_ratio: float = 0.80,
        val_ratio: float = 0.10,
        test_ratio: float = 0.10,
        seed: int = 42,
        version: str = "1.0.0",
    ) -> CuratedDataset:
        """Curate candidate samples through quality gate, deduplication, governance, and split partitioning."""
        if not math.isclose(train_ratio + val_ratio + test_ratio, 1.0, rel_tol=1e-5):
            raise ValueError("Split ratios must sum to 1.0.")

        # Step 1: Quality & Privacy Gate
        passed_samples: List[CandidateSample] = []
        for candidate in candidates:
            res = self.quality_gate.evaluate(candidate)
            if res.passed and res.scrubbed_sample is not None:
                passed_samples.append(res.scrubbed_sample)

        # Step 2: Deduplication
        deduped_samples, _ = self.deduplicator.filter_duplicates(passed_samples)

        # Step 3: Mixture Governance (Synthetic Cap <= 20%)
        governed_samples, gov_report = self.mixture_governor.govern_mixture(deduped_samples)

        # Step 4: Deterministic Splitting
        rng = random.Random(seed)
        shuffled = list(governed_samples)
        rng.shuffle(shuffled)

        n_total = len(shuffled)
        n_train = int(n_total * train_ratio)
        n_val = int(n_total * val_ratio)
        
        train_samples = shuffled[:n_train]
        val_samples = shuffled[n_train : n_train + n_val]
        test_samples = shuffled[n_train + n_val :]

        # Compute split hashes
        split_hashes = {
            "train": [s.compute_content_hash() for s in train_samples],
            "validation": [s.compute_content_hash() for s in val_samples],
            "test": [s.compute_content_hash() for s in test_samples],
        }

        composite_checksum = self._compute_composite_checksum(split_hashes)

        synthetic_count = sum(1 for s in governed_samples if s.is_synthetic)
        synthetic_ratio = synthetic_count / n_total if n_total > 0 else 0.0

        manifest = DatasetManifest(
            version=version,
            seed=seed,
            total_samples=n_total,
            split_counts={
                "train": len(train_samples),
                "validation": len(val_samples),
                "test": len(test_samples),
            },
            synthetic_count=synthetic_count,
            synthetic_ratio=round(synthetic_ratio, 4),
            domain_distribution=gov_report.get("domain_distribution", {}),
            sample_hashes=split_hashes,
            dataset_checksum=composite_checksum,
            is_protected={"train": False, "validation": True, "test": True},
        )

        return CuratedDataset(
            train=train_samples,
            validation=val_samples,
            test=test_samples,
            manifest=manifest,
        )
