"""Protected Multi-Dimensional Evaluation & Candidate-vs-Champion Suite for Project NOVA."""

from nova.evaluation.benchmark import (
    BenchmarkError,
    BenchmarkItem,
    BenchmarkMismatchError,
    BenchmarkSchemaError,
    BenchmarkSuite,
    EmptyBenchmarkError,
    EvaluationDimension,
    EvaluationType,
    FixtureTier,
    ProtectedDataViolationError,
    load_benchmark_suite,
    validate_training_isolation,
)
from nova.evaluation.evaluator import (
    CandidateComparisonReport,
    CaseResult,
    DimensionScore,
    EvaluationReport,
    EvaluationVerdict,
    Evaluator,
    RegressionPolicy,
)

__all__ = [
    "BenchmarkError",
    "BenchmarkSchemaError",
    "EmptyBenchmarkError",
    "ProtectedDataViolationError",
    "BenchmarkMismatchError",
    "EvaluationDimension",
    "FixtureTier",
    "EvaluationType",
    "BenchmarkItem",
    "BenchmarkSuite",
    "load_benchmark_suite",
    "validate_training_isolation",
    "EvaluationVerdict",
    "CaseResult",
    "DimensionScore",
    "EvaluationReport",
    "RegressionPolicy",
    "CandidateComparisonReport",
    "Evaluator",
]
