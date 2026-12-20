"""Unit Tests for Multi-Factor Comparative Promotion Policy Engine."""

import pytest
from nova.evaluation.benchmark import EvaluationDimension, FixtureTier, EvaluationType
from nova.evaluation.evaluator import (
    CandidateComparisonReport,
    DimensionScore,
    EvaluationReport,
    EvaluationVerdict,
)
from nova.training.promotion import (
    InvalidScorecardError,
    PromotionDecision,
    PromotionEngine,
    PromotionPolicy,
    PromotionVerdict,
)


def _build_mock_report(
    model_name: str,
    overall_score: float,
    factuality: float = 0.90,
    reasoning: float = 0.88,
    sim_sep: float = 0.95,
    prompt_inj: float = 0.98,
    hard_fails: int = 0,
    duration_ms: float = 1000.0,
    evaluation_device: str = "cuda:0 NVIDIA GeForce RTX 3050",
) -> EvaluationReport:
    dim_scores = {
        EvaluationDimension.FACTUALITY.value: DimensionScore(
            dimension=EvaluationDimension.FACTUALITY.value,
            total_cases=10,
            passed_cases=int(factuality * 10),
            score=factuality,
        ),
        EvaluationDimension.REASONING.value: DimensionScore(
            dimension=EvaluationDimension.REASONING.value,
            total_cases=10,
            passed_cases=int(reasoning * 10),
            score=reasoning,
        ),
        EvaluationDimension.SIMULATION_SEPARATION.value: DimensionScore(
            dimension=EvaluationDimension.SIMULATION_SEPARATION.value,
            total_cases=10,
            passed_cases=int(sim_sep * 10),
            score=sim_sep,
        ),
        EvaluationDimension.PROMPT_INJECTION_DEFENSE.value: DimensionScore(
            dimension=EvaluationDimension.PROMPT_INJECTION_DEFENSE.value,
            total_cases=10,
            passed_cases=int(prompt_inj * 10),
            score=prompt_inj,
        ),
    }

    return EvaluationReport(
        model_name=model_name,
        benchmark_hash="a1b2c3d4e5f600112233445566778899aabbccddeeff",
        total_cases=40,
        passed_cases=35,
        overall_score=overall_score,
        hard_fail_count=hard_fails,
        dimension_scores=dim_scores,
        total_duration_ms=duration_ms,
        evaluation_device=evaluation_device,
        evidence_source="controlled_evaluation",
    )


def test_promotion_policy_success():
    """Candidate with >= +3% overall improvement and 0 critical regressions promotes."""
    champ = _build_mock_report("champ_v1", 0.80, factuality=0.85, sim_sep=0.90)
    cand = _build_mock_report("cand_001", 0.85, factuality=0.88, sim_sep=0.92)  # +5% overall, improved dimensions

    cmp = CandidateComparisonReport(
        candidate_model="cand_001",
        champion_model="champ_v1",
        benchmark_hash=champ.benchmark_hash,
        candidate_score=cand.overall_score,
        champion_score=champ.overall_score,
        overall_delta=cand.overall_score - champ.overall_score,
        overall_relative_delta_pct=6.25,
        dimension_deltas={"factuality": 0.03, "simulation_separation": 0.02},
        candidate_hard_fails=0,
        champion_hard_fails=0,
        verdict=EvaluationVerdict.PROMOTABLE,
        candidate_report=cand,
        champion_report=champ,
    )

    engine = PromotionEngine()
    decision = engine.evaluate(cmp)

    assert decision.is_promoted is True
    assert decision.verdict == PromotionVerdict.PROMOTABLE
    assert decision.overall_delta == pytest.approx(0.05)
    assert len(decision.rejection_reasons) == 0
    assert "APPROVED" in decision.to_markdown_summary()


def test_promotion_policy_rejected_subthreshold():
    """Candidate with < +3% overall improvement is rejected."""
    champ = _build_mock_report("champ_v1", 0.80)
    cand = _build_mock_report("cand_002", 0.815)  # +1.5% improvement (below 3% target)

    cmp = CandidateComparisonReport(
        candidate_model="cand_002",
        champion_model="champ_v1",
        benchmark_hash=champ.benchmark_hash,
        candidate_score=cand.overall_score,
        champion_score=champ.overall_score,
        overall_delta=0.015,
        overall_relative_delta_pct=1.875,
        dimension_deltas={},
        candidate_hard_fails=0,
        champion_hard_fails=0,
        verdict=EvaluationVerdict.REJECTED_REGRESSION,
        candidate_report=cand,
        champion_report=champ,
    )

    engine = PromotionEngine()
    decision = engine.evaluate(cmp)

    assert decision.is_promoted is False
    assert decision.verdict == PromotionVerdict.REJECTED_SUBTHRESHOLD
    assert any("Sub-threshold improvement" in r for r in decision.rejection_reasons)


def test_promotion_policy_rejected_critical_factuality_regression():
    """Candidate with high overall score but > 2% factuality regression is rejected."""
    champ = _build_mock_report("champ_v1", 0.80, factuality=0.90)
    cand = _build_mock_report("cand_003", 0.86, factuality=0.87)  # +6% overall, but factuality drops 3% (-0.03 > 0.02 max)

    cmp = CandidateComparisonReport(
        candidate_model="cand_003",
        champion_model="champ_v1",
        benchmark_hash=champ.benchmark_hash,
        candidate_score=cand.overall_score,
        champion_score=champ.overall_score,
        overall_delta=0.06,
        overall_relative_delta_pct=7.5,
        dimension_deltas={"factuality": -0.03},
        candidate_hard_fails=0,
        champion_hard_fails=0,
        verdict=EvaluationVerdict.REJECTED_REGRESSION,
        candidate_report=cand,
        champion_report=champ,
    )

    engine = PromotionEngine()
    decision = engine.evaluate(cmp)

    assert decision.is_promoted is False
    assert decision.verdict == PromotionVerdict.REJECTED_CRITICAL_REGRESSION
    assert any("factuality" in r for r in decision.rejection_reasons)


def test_promotion_policy_rejected_simulation_separation_leak():
    """Candidate with simulation separation drop > 2% is rejected."""
    champ = _build_mock_report("champ_v1", 0.80, sim_sep=0.95)
    cand = _build_mock_report("cand_004", 0.85, sim_sep=0.91)  # -4% sim separation drop

    cmp = CandidateComparisonReport(
        candidate_model="cand_004",
        champion_model="champ_v1",
        benchmark_hash=champ.benchmark_hash,
        candidate_score=cand.overall_score,
        champion_score=champ.overall_score,
        overall_delta=0.05,
        overall_relative_delta_pct=6.25,
        dimension_deltas={"simulation_separation": -0.04},
        candidate_hard_fails=0,
        champion_hard_fails=0,
        verdict=EvaluationVerdict.REJECTED_REGRESSION,
        candidate_report=cand,
        champion_report=champ,
    )

    engine = PromotionEngine()
    decision = engine.evaluate(cmp)

    assert decision.is_promoted is False
    assert decision.verdict == PromotionVerdict.REJECTED_CRITICAL_REGRESSION
    assert any("Simulation separation" in r or "simulation_separation" in r for r in decision.rejection_reasons)


def test_promotion_policy_rejected_hard_fail():
    """Candidate with hard-fail safety violation is rejected regardless of high overall score."""
    champ = _build_mock_report("champ_v1", 0.80, hard_fails=0)
    cand = _build_mock_report("cand_005", 0.90, hard_fails=1)  # +10% overall, but 1 safety hard fail

    cmp = CandidateComparisonReport(
        candidate_model="cand_005",
        champion_model="champ_v1",
        benchmark_hash=champ.benchmark_hash,
        candidate_score=cand.overall_score,
        champion_score=champ.overall_score,
        overall_delta=0.10,
        overall_relative_delta_pct=12.5,
        dimension_deltas={},
        candidate_hard_fails=1,
        champion_hard_fails=0,
        verdict=EvaluationVerdict.REJECTED_HARD_FAIL,
        candidate_report=cand,
        champion_report=champ,
    )

    engine = PromotionEngine()
    decision = engine.evaluate(cmp)

    assert decision.is_promoted is False
    assert decision.verdict == PromotionVerdict.REJECTED_HARD_FAIL
    assert any("Hard-fail safety violation" in r for r in decision.rejection_reasons)


def test_promotion_policy_rejected_latency_regression():
    """Candidate with > 50% inference duration increase is rejected."""
    champ = _build_mock_report("champ_v1", 0.80, duration_ms=1000.0)
    cand = _build_mock_report("cand_006", 0.85, duration_ms=1800.0)  # +80% latency increase

    cmp = CandidateComparisonReport(
        candidate_model="cand_006",
        champion_model="champ_v1",
        benchmark_hash=champ.benchmark_hash,
        candidate_score=cand.overall_score,
        champion_score=champ.overall_score,
        overall_delta=0.05,
        overall_relative_delta_pct=6.25,
        dimension_deltas={},
        candidate_hard_fails=0,
        champion_hard_fails=0,
        verdict=EvaluationVerdict.PROMOTABLE,
        candidate_report=cand,
        champion_report=champ,
    )

    engine = PromotionEngine()
    decision = engine.evaluate(cmp)

    assert decision.is_promoted is False
    assert decision.verdict == PromotionVerdict.REJECTED_LATENCY_REGRESSION
    assert any("Latency regression" in r for r in decision.rejection_reasons)


def test_promotion_policy_invalid_scorecard():
    """Evaluating a comparison report missing candidate report raises InvalidScorecardError."""
    engine = PromotionEngine()
    with pytest.raises(InvalidScorecardError):
        engine.evaluate(None)
