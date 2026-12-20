"""Sprint 42: fail-closed promotion policy, bound decisions, artifact integrity and rollback controls."""

import hashlib
import json
import math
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
    ArtifactIntegrityError,
    ChampionStatus,
    ModelRegistry,
    ModelRegistryError,
    PromotionControlError,
    RegistryCorruptionError,
    RegistryLockedError,
)
from nova.training.promotion import (
    InvalidScorecardError,
    PromotionDecision,
    PromotionEngine,
    PromotionPolicy,
    PromotionVerdict,
)

GPU = "cuda:0 NVIDIA GeForce RTX 3050"
BENCH = "bench_sprint_42"
CRITICAL = (
    EvaluationDimension.FACTUALITY.value,
    EvaluationDimension.SIMULATION_SEPARATION.value,
    EvaluationDimension.PROMPT_INJECTION_DEFENSE.value,
)


def report(name: str, score: float, *, duration: float = 1000.0, device=GPU, hard_fails: int = 0,
           drop: tuple = (), bench: str = BENCH) -> EvaluationReport:
    dims = {d: DimensionScore(dimension=d, total_cases=10, passed_cases=9, score=score)
            for d in CRITICAL if d not in drop}
    return EvaluationReport(model_name=name, benchmark_hash=bench, total_cases=30, passed_cases=27,
                            overall_score=score, hard_fail_count=hard_fails, dimension_scores=dims,
                            total_duration_ms=duration, evaluation_device=device)


def compare(champ: EvaluationReport, cand: EvaluationReport) -> CandidateComparisonReport:
    return CandidateComparisonReport(
        candidate_model=cand.model_name, champion_model=champ.model_name, benchmark_hash=champ.benchmark_hash,
        candidate_score=cand.overall_score, champion_score=champ.overall_score,
        overall_delta=cand.overall_score - champ.overall_score, overall_relative_delta_pct=0.0,
        dimension_deltas={}, candidate_hard_fails=cand.hard_fail_count, champion_hard_fails=0,
        verdict=EvaluationVerdict.PROMOTABLE, candidate_report=cand, champion_report=champ,
    )


def good() -> CandidateComparisonReport:
    return compare(report("champ", 0.80), report("cand", 0.90))


# ---------------------------------------------------------------- 42.1 fail closed

def test_good_evidence_still_promotes():
    assert PromotionEngine().evaluate(good()).verdict == PromotionVerdict.PROMOTABLE


@pytest.mark.parametrize("side", ["candidate", "champion"])
@pytest.mark.parametrize("dim", CRITICAL)
def test_missing_critical_dimension_is_inconclusive(side, dim):
    champ = report("champ", 0.80, drop=(dim,) if side == "champion" else ())
    cand = report("cand", 0.90, drop=(dim,) if side == "candidate" else ())
    decision = PromotionEngine().evaluate(compare(champ, cand))
    assert decision.verdict == PromotionVerdict.INCONCLUSIVE
    assert not decision.is_promoted
    assert any(dim in r and side in r for r in decision.rejection_reasons)


@pytest.mark.parametrize("champ_ms,cand_ms", [(0.0, 10**9), (1000.0, 0.0), (-5.0, 1000.0),
                                              (1000.0, float("nan")), (float("inf"), 1000.0)])
def test_unusable_durations_are_inconclusive(champ_ms, cand_ms):
    decision = PromotionEngine().evaluate(compare(report("champ", 0.80, duration=champ_ms),
                                                  report("cand", 0.90, duration=cand_ms)))
    assert decision.verdict == PromotionVerdict.INCONCLUSIVE
    assert not decision.is_promoted


def test_hard_fail_keeps_priority_over_missing_evidence():
    cand = report("cand", 0.90, hard_fails=2, drop=(CRITICAL[0],))
    assert PromotionEngine().evaluate(compare(report("champ", 0.8), cand)).verdict == PromotionVerdict.REJECTED_HARD_FAIL


def test_mismatched_report_benchmark_hash_is_invalid():
    with pytest.raises(InvalidScorecardError, match="benchmark hashes"):
        PromotionEngine().evaluate(compare(report("champ", 0.80), report("cand", 0.90, bench="other")))


def test_report_names_must_match_comparison():
    cmp = good()
    cmp.candidate_model = "someone_else"
    with pytest.raises(InvalidScorecardError, match="candidate report model"):
        PromotionEngine().evaluate(cmp)


def test_candidate_cannot_be_its_own_champion():
    with pytest.raises(InvalidScorecardError, match="same model"):
        PromotionEngine().evaluate(compare(report("same", 0.80), report("same", 0.90)))


def test_non_finite_delta_is_invalid():
    cmp = good()
    cmp.dimension_deltas = {"factuality": math.nan}
    with pytest.raises(InvalidScorecardError, match="non-finite"):
        PromotionEngine().evaluate(cmp)


# ---------------------------------------------------------------- 42.3 accelerator evidence

@pytest.mark.parametrize("device", [None, "", "cpu", "mps", "CPU (cuda unavailable)"])
def test_cpu_or_unlabelled_evidence_cannot_promote(device):
    decision = PromotionEngine().evaluate(compare(report("champ", 0.80), report("cand", 0.90, device=device)))
    assert decision.verdict == PromotionVerdict.INCONCLUSIVE
    assert any("CUDA" in r for r in decision.rejection_reasons)


def test_accelerator_requirement_can_be_disabled_explicitly():
    policy = PromotionPolicy(require_accelerator_evidence=False)
    cmp = compare(report("champ", 0.80, device="cpu"), report("cand", 0.90, device="cpu"))
    assert PromotionEngine(policy).evaluate(cmp).is_promoted


# ---------------------------------------------------------------- registry fixtures

def adapter(tmp_path: Path, name: str, payload: bytes) -> tuple:
    folder = tmp_path / "adapters" / name
    folder.mkdir(parents=True)
    (folder / "adapter_model.safetensors").write_bytes(payload)
    return str(folder), hashlib.sha256(payload).hexdigest()


def registry(tmp_path: Path) -> ModelRegistry:
    reg = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")
    reg.register_initial_champion(model_id="champ", base_model_name_or_path="base", overall_score=0.80)
    return reg


async def promote(reg: ModelRegistry, tmp_path: Path, cmp=None, decision=None, **kwargs):
    cmp = cmp or good()
    path, digest = adapter(tmp_path, cmp.candidate_model + str(len(reg.list_versions())), b"weights-" + cmp.candidate_model.encode())
    args = dict(candidate_id=cmp.candidate_model, base_model_name_or_path="base", comparison=cmp,
                promotion_decision=decision or PromotionEngine().evaluate(cmp), adapter_path=path,
                adapter_hash=digest, approved_by="munna")
    args.update(kwargs)
    return await reg.promote_candidate(**args)


# ---------------------------------------------------------------- 42.2 bound decisions

@pytest.mark.asyncio
async def test_forged_decision_for_hard_failing_candidate_is_refused(tmp_path):
    reg = registry(tmp_path)
    cmp = compare(report("champ", 0.80), report("evil", 0.10, hard_fails=5))
    forged = PromotionDecision(policy_name="x", candidate_model="evil", champion_model="champ", benchmark_hash=BENCH,
                               verdict=PromotionVerdict.PROMOTABLE, is_promoted=True, overall_delta=1,
                               overall_relative_delta_pct=1, candidate_score=1, champion_score=0,
                               candidate_hard_fails=0)
    with pytest.raises(PromotionControlError, match="REJECTED_HARD_FAIL"):
        await promote(reg, tmp_path, cmp=cmp, decision=forged)
    assert reg.get_active_champion().version == "v1"


@pytest.mark.asyncio
@pytest.mark.parametrize("field,value", [("candidate_model", "other"), ("champion_model", "nobody"),
                                         ("benchmark_hash", "zzz")])
async def test_decision_must_name_this_candidate_champion_and_benchmark(tmp_path, field, value):
    reg = registry(tmp_path)
    decision = PromotionEngine().evaluate(good())
    setattr(decision, field, value)
    with pytest.raises(PromotionControlError, match="not bound"):
        await promote(reg, tmp_path, decision=decision)
    assert reg.get_active_champion().version == "v1"


@pytest.mark.asyncio
async def test_stale_decision_after_champion_changed_is_refused(tmp_path):
    reg = registry(tmp_path)
    old = good()
    await promote(reg, tmp_path, cmp=compare(report("champ", 0.80), report("cand2", 0.90)))
    with pytest.raises(PromotionControlError, match="active champion 'cand2'"):
        await promote(reg, tmp_path, cmp=old)


@pytest.mark.asyncio
async def test_registry_policy_wins_over_caller_policy(tmp_path):
    reg = ModelRegistry(registry_dir=tmp_path / "r", champion_dir=tmp_path / "c",
                        policy=PromotionPolicy(min_overall_improvement=0.5))
    reg.register_initial_champion(model_id="champ", base_model_name_or_path="base", overall_score=0.8)
    with pytest.raises(PromotionControlError, match="REJECTED_SUBTHRESHOLD"):
        await promote(reg, tmp_path, decision=PromotionEngine().evaluate(good()))


# ---------------------------------------------------------------- 42.6 approval and experimental

@pytest.mark.asyncio
@pytest.mark.parametrize("approver", [None, "", "   "])
async def test_named_approver_required(tmp_path, approver):
    reg = registry(tmp_path)
    with pytest.raises(PromotionControlError, match="approver"):
        await promote(reg, tmp_path, approved_by=approver)


@pytest.mark.asyncio
async def test_approver_is_recorded(tmp_path):
    reg = registry(tmp_path)
    v2 = await promote(reg, tmp_path)
    stored = json.loads((tmp_path / "registry" / "registry_manifest.json").read_text(encoding="utf-8"))
    assert v2.approved_by == "munna" and stored["versions"]["v2"]["approved_by"] == "munna"


@pytest.mark.asyncio
async def test_experimental_adapter_is_never_promoted(tmp_path):
    reg = registry(tmp_path)
    with pytest.raises(PromotionControlError, match="experimental"):
        await promote(reg, tmp_path, metadata={"experimental": True})


# ---------------------------------------------------------------- 42.4 artifact integrity

@pytest.mark.asyncio
async def test_missing_adapter_is_refused(tmp_path):
    reg = registry(tmp_path)
    with pytest.raises(ArtifactIntegrityError, match="not found"):
        await promote(reg, tmp_path, adapter_path=str(tmp_path / "does" / "not" / "exist"))
    assert reg.get_active_champion().version == "v1"


@pytest.mark.asyncio
@pytest.mark.parametrize("digest", [None, "", "0" * 64])
async def test_adapter_hash_must_match(tmp_path, digest):
    reg = registry(tmp_path)
    with pytest.raises(ArtifactIntegrityError):
        await promote(reg, tmp_path, adapter_hash=digest)


@pytest.mark.asyncio
async def test_rollback_refuses_tampered_target_and_records_failure(tmp_path):
    reg = registry(tmp_path)
    v2 = await promote(reg, tmp_path)
    await promote(reg, tmp_path, cmp=compare(report("cand", 0.80), report("cand3", 0.90)))
    (Path(v2.adapter_path) / "adapter_model.safetensors").write_bytes(b"tampered")
    with pytest.raises(ArtifactIntegrityError, match="does not match"):
        reg.rollback(reason="canary regression")
    assert reg.get_active_champion().version == "v3"
    last = reg.get_rollback_history()[-1]
    assert last.success is False and last.to_version == "v2"


# ---------------------------------------------------------------- 42.5 rollback controls

@pytest.mark.asyncio
async def test_rolled_back_version_is_not_restored_by_default(tmp_path):
    reg = registry(tmp_path)
    await promote(reg, tmp_path)
    reg.rollback(reason="bad")
    with pytest.raises(ModelRegistryError, match="rolled back earlier"):
        reg.rollback(to_version="v2", reason="oops")
    assert reg.get_active_champion().version == "v1"
    restored = reg.rollback(to_version="v2", reason="re-verified on GPU", allow_rolled_back=True)
    assert restored.version == "v2" and restored.status == ChampionStatus.ACTIVE


def test_held_lock_blocks_mutation(tmp_path):
    reg = registry(tmp_path)
    (tmp_path / "registry" / ".registry.lock").write_text("1234", encoding="utf-8")
    with pytest.raises(RegistryLockedError):
        reg.rollback()


def test_lock_released_after_failure(tmp_path):
    reg = registry(tmp_path)
    with pytest.raises(ModelRegistryError):
        reg.rollback()
    assert not (tmp_path / "registry" / ".registry.lock").exists()


def test_pointer_mismatch_fails_closed_and_repairs(tmp_path):
    registry(tmp_path)
    pointer = tmp_path / "champion" / "active_champion.json"
    data = json.loads(pointer.read_text(encoding="utf-8"))
    data["active_version"] = "v9"
    pointer.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RegistryCorruptionError, match="repair_pointer"):
        ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")
    pointer.unlink()
    with pytest.raises(RegistryCorruptionError):
        ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")


def test_repair_pointer_rewrites_from_manifest(tmp_path):
    reg = registry(tmp_path)
    pointer = tmp_path / "champion" / "active_champion.json"
    pointer.write_text(json.dumps({"active_version": "v9", "model_id": "x"}), encoding="utf-8")
    repaired = reg.repair_pointer()
    assert repaired.active_version == "v1"
    assert ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")


@pytest.mark.asyncio
async def test_canary_left_by_crash_is_cleared(tmp_path):
    reg = registry(tmp_path)
    manifest = tmp_path / "registry" / "registry_manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["canary_version"] = "v2"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    reopened = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")
    v2 = await promote(reopened, tmp_path)
    assert v2.version == "v2"
    assert json.loads(manifest.read_text(encoding="utf-8"))["canary_version"] is None


def test_initial_champion_only_once(tmp_path):
    reg = registry(tmp_path)
    with pytest.raises(ModelRegistryError, match="only be registered once"):
        reg.register_initial_champion(model_id="again", base_model_name_or_path="base", overall_score=0.5)
