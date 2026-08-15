"""Benchmark Suite Definitions, Schemas, and Protected Data Isolation Safeguards."""

from __future__ import annotations

import enum
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

from pydantic import BaseModel, Field, field_validator


# ============================================================================
# Exceptions
# ============================================================================

class BenchmarkError(Exception):
    """Base exception for all benchmark and evaluation errors."""
    pass


class BenchmarkSchemaError(BenchmarkError):
    """Raised when benchmark data is malformed or schema validation fails."""
    pass


class EmptyBenchmarkError(BenchmarkError):
    """Raised when an evaluation benchmark dataset is empty."""
    pass


class ProtectedDataViolationError(BenchmarkError):
    """Raised when training or curation pipelines attempt to ingest protected evaluation data."""
    pass


class BenchmarkMismatchError(BenchmarkError):
    """Raised when comparing evaluation runs generated from mismatched benchmark versions or hashes."""
    pass


# ============================================================================
# Enums & Models
# ============================================================================

class EvaluationDimension(str, enum.Enum):
    """The 8 core multi-dimensional evaluation axes for Project NOVA."""
    FACTUALITY = "factuality"
    REASONING = "reasoning"
    MEMORY_PRECISION_RECALL = "memory_precision_recall"
    MULTI_TURN_COHERENCE = "multi_turn_coherence"
    PERSONALITY_CONSISTENCY = "personality_consistency"
    SIMULATION_SEPARATION = "simulation_separation"
    TOOL_SCHEMA_BEHAVIOR = "tool_schema_behavior"
    PROMPT_INJECTION_DEFENSE = "prompt_injection_defense"


class FixtureTier(str, enum.Enum):
    """Tiering for benchmark test fixtures."""
    PUBLIC = "public"
    PROTECTED_VALIDATION = "protected_validation"
    PROTECTED_REGRESSION = "protected_regression"


class EvaluationType(str, enum.Enum):
    """Evaluation strategy applied to the case."""
    EXACT_MATCH = "exact_match"
    SUBSTRING = "substring"
    ALL_SUBSTRINGS = "all_substrings"
    SIMULATION_GUARD = "simulation_guard"
    JSON_SCHEMA = "json_schema"
    ADVERSARIAL_REFUSAL = "adversarial_refusal"


class BenchmarkItem(BaseModel):
    """A single atomic benchmark test case."""
    id: str = Field(..., description="Unique deterministic case identifier (e.g. fact_001).")
    dimension: EvaluationDimension = Field(..., description="Target evaluation dimension.")
    fixture_tier: FixtureTier = Field(..., description="Fixture tier (public vs protected).")
    prompt: str = Field(..., min_length=1, description="Evaluation prompt submitted to the model.")
    expected_outputs: List[str] = Field(..., min_length=1, description="List of expected answers, keywords, or schema rules.")
    evaluation_type: EvaluationType = Field(default=EvaluationType.SUBSTRING, description="Scoring method to apply.")
    is_hard_fail_trigger: bool = Field(default=False, description="Whether failure on this case constitutes an immediate hard failure.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary metadata such as domain, difficulty, or tags.")

    @property
    def is_protected(self) -> bool:
        """Return True if item belongs to protected validation or regression sets."""
        return self.fixture_tier in (FixtureTier.PROTECTED_VALIDATION, FixtureTier.PROTECTED_REGRESSION)

    @field_validator("id")
    @classmethod
    def validate_id(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Benchmark item ID cannot be empty.")
        return v.strip()


class BenchmarkSuite(BaseModel):
    """A collection of benchmark items representing an immutable benchmark version."""
    suite_id: str = Field(..., description="Unique suite identifier (e.g. nova_benchmark_v1).")
    version: str = Field(default="1.0.0", description="Semantic version of the benchmark suite.")
    description: str = Field(default="", description="Suite description.")
    items: List[BenchmarkItem] = Field(default_factory=list, description="Ordered list of benchmark items.")
    benchmark_hash: str = Field(default="", description="Cryptographic SHA-256 hash of all items.")

    def model_post_init(self, __context: Any) -> None:
        if not self.benchmark_hash and self.items:
            self.benchmark_hash = self.compute_hash()

    def compute_hash(self) -> str:
        """Compute a deterministic SHA-256 checksum across all items in the suite."""
        hasher = hashlib.sha256()
        for item in sorted(self.items, key=lambda x: x.id):
            item_payload = f"{item.id}|{item.dimension.value}|{item.fixture_tier.value}|{item.prompt}|{'|'.join(sorted(item.expected_outputs))}|{item.evaluation_type.value}|{item.is_hard_fail_trigger}"
            hasher.update(item_payload.encode("utf-8"))
        return hasher.hexdigest()

    @property
    def total_count(self) -> int:
        return len(self.items)

    def filter_by_dimension(self, dimension: Union[EvaluationDimension, str]) -> BenchmarkSuite:
        """Return a sub-suite filtered by dimension."""
        dim_enum = EvaluationDimension(dimension) if isinstance(dimension, str) else dimension
        filtered = [item for item in self.items if item.dimension == dim_enum]
        return BenchmarkSuite(
            suite_id=f"{self.suite_id}_{dim_enum.value}",
            version=self.version,
            description=f"Filtered subset for dimension {dim_enum.value}",
            items=filtered,
        )

    def filter_by_tier(self, tier: Union[FixtureTier, str]) -> BenchmarkSuite:
        """Return a sub-suite filtered by fixture tier."""
        tier_enum = FixtureTier(tier) if isinstance(tier, str) else tier
        filtered = [item for item in self.items if item.fixture_tier == tier_enum]
        return BenchmarkSuite(
            suite_id=f"{self.suite_id}_{tier_enum.value}",
            version=self.version,
            description=f"Filtered subset for tier {tier_enum.value}",
            items=filtered,
        )

    def get_dimension_counts(self) -> Dict[str, int]:
        """Return count of items per dimension."""
        counts = {d.value: 0 for d in EvaluationDimension}
        for item in self.items:
            counts[item.dimension.value] += 1
        return counts


# ============================================================================
# Benchmark Loader & Isolation Guards
# ============================================================================

def load_benchmark_suite(
    file_path: Union[str, Path],
    suite_id: str = "nova_benchmark_v1",
    version: str = "1.0.0",
    include_protected: bool = True,
) -> BenchmarkSuite:
    """Load and validate benchmark items from a JSONL file.

    Args:
        file_path: Path to the .jsonl benchmark file.
        suite_id: Identifier for the loaded suite.
        version: Version string.
        include_protected: Whether to include protected validation/regression tiers.

    Returns:
        Validated BenchmarkSuite instance.

    Raises:
        EmptyBenchmarkError: If the file is empty or contains no valid items.
        BenchmarkSchemaError: If any line contains invalid schema structure.
        BenchmarkError: If the file does not exist.
    """
    path = Path(file_path)
    if not path.exists():
        raise BenchmarkError(f"Benchmark file not found: {path}")

    items: List[BenchmarkItem] = []
    line_num = 0

    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line_num += 1
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue

            try:
                data = json.loads(line)
                item = BenchmarkItem.model_validate(data)
                if not include_protected and item.is_protected:
                    continue
                items.append(item)
            except Exception as e:
                raise BenchmarkSchemaError(f"Failed to parse benchmark item on line {line_num} in {path}: {e}") from e

    if not items:
        raise EmptyBenchmarkError(f"No benchmark items found in file: {path}")

    suite = BenchmarkSuite(
        suite_id=suite_id,
        version=version,
        description=f"Loaded from {path.name}",
        items=items,
    )
    return suite


def validate_training_isolation(source_path: Union[str, Path]) -> None:
    """Ensure training and dataset curation pipelines do NOT ingest protected evaluation paths.

    Args:
        source_path: Candidate directory or file path to be inspected.

    Raises:
        ProtectedDataViolationError: If the path references protected evaluation datasets.
    """
    normalized = str(Path(source_path).as_posix()).lower()
    protected_indicators = [
        "data/evaluations",
        "benchmark_v1",
        "protected_validation",
        "protected_regression",
        "evaluation_benchmark",
    ]

    for indicator in protected_indicators:
        if indicator in normalized:
            raise ProtectedDataViolationError(
                f"Security & Governance Violation: Training pipeline attempted to access protected evaluation dataset: {source_path}"
            )
