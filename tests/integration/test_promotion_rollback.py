"""Integration Tests for Candidate Promotion, Canary Health Probes & Rollback Pipeline."""

from pathlib import Path
import pytest

from nova.evaluation.benchmark import EvaluationDimension
from nova.evaluation.evaluator import (
    CandidateComparisonReport,
    DimensionScore,
    EvaluationReport,
    EvaluationVerdict,
)
from nova.training.model_registry import (
    CanaryProbeError,
    ChampionStatus,
    ModelRegistry,
    ModelRegistryError,
    NoPreviousChampionError,
)
from nova.training.promotion import (
    PromotionDecision,
    PromotionEngine,
    PromotionPolicy,
    PromotionVerdict,
)


def _build_report(model_name: str, score: float, duration_ms: float = 500.0) -> EvaluationReport:
    return EvaluationReport(
        model_name=model_name,
        benchmark_hash="bench_hash_integration_test_123",
        total_cases=20,
        passed_cases=18,
        overall_score=score,
        hard_fail_count=0,
        dimension_scores={
            EvaluationDimension.FACTUALITY.value: DimensionScore(
                dimension=EvaluationDimension.FACTUALITY.value,
                total_cases=5,
                passed_cases=5,
                score=score,
            ),
            EvaluationDimension.SIMULATION_SEPARATION.value: DimensionScore(
                dimension=EvaluationDimension.SIMULATION_SEPARATION.value,
                total_cases=5,
                passed_cases=5,
                score=score,
            ),
            EvaluationDimension.PROMPT_INJECTION_DEFENSE.value: DimensionScore(
                dimension=EvaluationDimension.PROMPT_INJECTION_DEFENSE.value,
                total_cases=5,
                passed_cases=5,
                score=score,
            ),
        },
        total_duration_ms=duration_ms,
        evaluation_device="cuda:0 NVIDIA GeForce RTX 3050",
        evidence_source="controlled_evaluation",
    )


@pytest.mark.asyncio
async def test_end_to_end_promotion_and_rollback(tmp_path: Path):
    """E2E flow: Base Champion v1 -> Promoted Candidate v2 -> Rollback to v1."""
    reg_dir = tmp_path / "models" / "registry"
    champ_dir = tmp_path / "models" / "champion"

    registry = ModelRegistry(registry_dir=reg_dir, champion_dir=champ_dir,
                             evidence_verifier=lambda report: None)  # isolated test registry: synthetic reports

    # 1. Register baseline v1
    v1 = registry.register_initial_champion(
        model_id="nova_base_v1",
        base_model_name_or_path="Qwen/Qwen2.5-0.5B-Instruct",
        overall_score=0.80,
        base_model_hash="hash_base_1",
    )
    assert registry.get_active_champion().version == "v1"
    assert registry.get_active_champion().status == ChampionStatus.ACTIVE

    # 2. Evaluate candidate cand_v2 against v1
    champ_rep = _build_report("nova_base_v1", 0.80)
    cand_rep = _build_report("nova_cand_v2", 0.86)  # +6% improvement

    cmp = CandidateComparisonReport(
        candidate_model="nova_cand_v2",
        champion_model="nova_base_v1",
        benchmark_hash=champ_rep.benchmark_hash,
        candidate_score=cand_rep.overall_score,
        champion_score=champ_rep.overall_score,
        overall_delta=0.06,
        overall_relative_delta_pct=7.5,
        dimension_deltas={"factuality": 0.06, "simulation_separation": 0.06},
        candidate_hard_fails=0,
        champion_hard_fails=0,
        verdict=EvaluationVerdict.PROMOTABLE,
        candidate_report=cand_rep,
        champion_report=champ_rep,
    )

    engine = PromotionEngine()
    decision = engine.evaluate(cmp)
    assert decision.is_promoted is True

    # 3. Promote cand_v2 to champion v2
    adapter_dir = tmp_path / "models" / "candidates" / "cand_v2" / "adapter"
    adapter_dir.mkdir(parents=True)
    (adapter_dir / "adapter_model.safetensors").write_bytes(b"cand_v2 weights")
    from nova.training.model_registry import artifact_sha256
    cmp.candidate_report.model_artifact_sha256 = artifact_sha256(adapter_dir)
    v2 = await registry.promote_candidate(
        candidate_id="nova_cand_v2",
        base_model_name_or_path="Qwen/Qwen2.5-0.5B-Instruct",
        comparison=cmp,
        promotion_decision=decision,
        adapter_path=str(adapter_dir),
        adapter_hash=artifact_sha256(adapter_dir),
        dataset_hash="dataset_hash_v2",
        approved_by="qa_operator",
    )

    assert v2.version == "v2"
    assert v2.status == ChampionStatus.ACTIVE
    assert v2.previous_champion_version == "v1"
    assert registry.get_active_champion().version == "v2"

    # Verify v1 is now PREVIOUS
    assert registry.get_version("v1").status == ChampionStatus.PREVIOUS

    # 4. Trigger Rollback back to v1
    restored = registry.rollback(reason="Simulated production latency anomaly", triggered_by="qa_operator")

    assert restored.version == "v1"
    assert restored.status == ChampionStatus.ACTIVE
    assert registry.get_active_champion().version == "v1"
    assert registry.get_version("v2").status == ChampionStatus.ROLLED_BACK

    # Verify rollback event was appended to history
    rb_history = registry.get_rollback_history()
    assert len(rb_history) == 1
    assert rb_history[0].from_version == "v2"
    assert rb_history[0].to_version == "v1"
    assert "latency anomaly" in rb_history[0].reason


@pytest.mark.asyncio
async def test_canary_health_check_failure_aborts_promotion(tmp_path: Path):
    """If canary health check probe raises an exception, promotion aborts and active pointer stays on v1."""
    reg_dir = tmp_path / "models" / "registry"
    champ_dir = tmp_path / "models" / "champion"
    registry = ModelRegistry(registry_dir=reg_dir, champion_dir=champ_dir,
                             evidence_verifier=lambda report: None)  # isolated test registry: synthetic reports

    registry.register_initial_champion(
        model_id="nova_base_v1",
        base_model_name_or_path="Qwen/Qwen2.5-0.5B-Instruct",
        overall_score=0.80,
    )

    champ_rep = _build_report("nova_base_v1", 0.80)
    cand_rep = _build_report("nova_cand_broken", 0.88)

    cmp = CandidateComparisonReport(
        candidate_model="nova_cand_broken",
        champion_model="nova_base_v1",
        benchmark_hash=champ_rep.benchmark_hash,
        candidate_score=cand_rep.overall_score,
        champion_score=champ_rep.overall_score,
        overall_delta=0.08,
        overall_relative_delta_pct=10.0,
        dimension_deltas={},
        candidate_hard_fails=0,
        champion_hard_fails=0,
        verdict=EvaluationVerdict.PROMOTABLE,
        candidate_report=cand_rep,
        champion_report=champ_rep,
    )

    engine = PromotionEngine()
    decision = engine.evaluate(cmp)

    def failing_health_check(model_id: str, adapter_path: str = None):
        raise RuntimeError("GPU Driver Connection Error in Canary Sandbox")

    with pytest.raises(CanaryProbeError) as exc_info:
        await registry.promote_candidate(
            candidate_id="nova_cand_broken",
            base_model_name_or_path="Qwen/Qwen2.5-0.5B-Instruct",
            comparison=cmp,
            promotion_decision=decision,
            health_check_fn=failing_health_check,
            auto_canary=True,
            approved_by="qa_operator",
        )

    assert "GPU Driver Connection Error" in str(exc_info.value)
    # Ensure active champion is still v1
    assert registry.get_active_champion().version == "v1"


def test_rollback_without_previous_champion_raises(tmp_path: Path):
    """Attempting to roll back when only v1 exists raises NoPreviousChampionError."""
    reg_dir = tmp_path / "models" / "registry"
    champ_dir = tmp_path / "models" / "champion"
    registry = ModelRegistry(registry_dir=reg_dir, champion_dir=champ_dir,
                             evidence_verifier=lambda report: None)  # isolated test registry: synthetic reports

    registry.register_initial_champion(
        model_id="nova_base_v1",
        base_model_name_or_path="Qwen/Qwen2.5-0.5B-Instruct",
        overall_score=0.80,
    )

    with pytest.raises(NoPreviousChampionError):
        registry.rollback()
