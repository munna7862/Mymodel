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
    artifact_sha256,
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
           drop: tuple = (), bench: str = BENCH, source: str = "controlled_evaluation") -> EvaluationReport:
    dims = {d: DimensionScore(dimension=d, total_cases=10, passed_cases=9, score=score)
            for d in CRITICAL if d not in drop}
    return EvaluationReport(model_name=name, benchmark_hash=bench, total_cases=30, passed_cases=27,
                            overall_score=score, hard_fail_count=hard_fails, dimension_scores=dims,
                            total_duration_ms=duration, evaluation_device=device, evidence_source=source)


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


@pytest.mark.asyncio
async def test_default_registry_never_activates(tmp_path):
    """A well-formed report with the controlled label, a CUDA label, the right digest and an approver
    still cannot activate a real candidate on a default registry."""
    reg = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")
    reg.register_initial_champion(model_id="champ", base_model_name_or_path="base", overall_score=0.80)
    cmp = good()
    assert PromotionEngine().evaluate(cmp).is_promoted
    with pytest.raises(PromotionControlError, match="activation is disabled"):
        await promote(reg, tmp_path, cmp=cmp)
    assert reg.get_active_champion().version == "v1"
    assert ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion").list_versions()[-1].version == "v1"


@pytest.mark.parametrize("source", ["unspecified", "synthetic", "manual"])
def test_label_only_evidence_cannot_promote(source):
    cmp = compare(report("champ", 0.80, source=source), report("cand", 0.90, source=source))
    decision = PromotionEngine().evaluate(cmp)
    assert decision.verdict == PromotionVerdict.INCONCLUSIVE
    assert any("controlled evaluation" in r for r in decision.rejection_reasons)


@pytest.mark.asyncio
async def test_registry_refuses_label_only_evidence_with_cuda_and_approver(tmp_path):
    """A CUDA label and a named approver on hand-built reports must not activate a real candidate."""
    reg = registry(tmp_path)
    cmp = compare(report("champ", 0.80, source="manual"), report("cand", 0.90, source="manual"))
    forged = PromotionEngine(PromotionPolicy(require_controlled_evidence=False)).evaluate(cmp)
    assert forged.is_promoted
    with pytest.raises(PromotionControlError, match="controlled evaluation"):
        await promote(reg, tmp_path, cmp=cmp, decision=forged)
    assert reg.get_active_champion().version == "v1"


def test_accelerator_requirement_can_be_disabled_explicitly():
    policy = PromotionPolicy(require_accelerator_evidence=False, require_controlled_evidence=False)
    cmp = compare(report("champ", 0.80, device="cpu"), report("cand", 0.90, device="cpu"))
    assert PromotionEngine(policy).evaluate(cmp).is_promoted


# ---------------------------------------------------------------- registry fixtures

def adapter(tmp_path: Path, name: str, payload: bytes) -> tuple:
    folder = tmp_path / "adapters" / name
    folder.mkdir(parents=True)
    (folder / "adapter_model.safetensors").write_bytes(payload)
    (folder / "adapter_config.json").write_text('{"r": 8}', encoding="utf-8")
    return str(folder), artifact_sha256(folder)


def isolated_test_evidence(report: EvaluationReport) -> None:
    """Explicitly isolated test registries accept synthetic reports so the transaction can be exercised.
    The default registry refuses every report (see test_default_registry_never_activates)."""


def registry(tmp_path: Path) -> ModelRegistry:
    reg = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion",
                        evidence_verifier=isolated_test_evidence)
    reg.register_initial_champion(model_id="champ", base_model_name_or_path="base", overall_score=0.80)
    return reg


async def promote(reg: ModelRegistry, tmp_path: Path, cmp=None, decision=None, evaluated=True, **kwargs):
    cmp = cmp or good()
    path, digest = adapter(tmp_path, cmp.candidate_model + str(len(reg.list_versions())), b"weights-" + cmp.candidate_model.encode())
    if evaluated:
        # Bind the reports to the artifacts they evaluated, as Sprint 41's evaluator will.
        cmp.candidate_report.model_artifact_sha256 = digest
        active = reg.get_active_champion()
        cmp.champion_report.model_artifact_sha256 = active.adapter_hash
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
                        policy=PromotionPolicy(min_overall_improvement=0.5),
                        evidence_verifier=isolated_test_evidence)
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
async def test_adapter_hash_must_match_the_evaluated_artifact(tmp_path, digest):
    reg = registry(tmp_path)
    with pytest.raises(PromotionControlError, match="model_artifact_sha256"):
        await promote(reg, tmp_path, adapter_hash=digest)


@pytest.mark.asyncio
async def test_recorded_hash_must_match_files_on_disk(tmp_path):
    reg = registry(tmp_path)
    cmp = good()
    cmp.candidate_report.model_artifact_sha256 = "0" * 64
    with pytest.raises(ArtifactIntegrityError, match="does not match"):
        await promote(reg, tmp_path, cmp=cmp, evaluated=False, adapter_hash="0" * 64)
    assert reg.get_active_champion().version == "v1"


@pytest.mark.asyncio
async def test_config_changed_after_evaluation_is_refused(tmp_path):
    reg = registry(tmp_path)
    cmp = good()
    path, digest = adapter(tmp_path, "evaluated", b"weights")
    cmp.candidate_report.model_artifact_sha256 = digest
    (Path(path) / "adapter_config.json").write_text('{"r": 64}', encoding="utf-8")
    with pytest.raises(ArtifactIntegrityError, match="does not match"):
        await promote(reg, tmp_path, cmp=cmp, evaluated=False, adapter_path=path, adapter_hash=digest)
    assert reg.get_active_champion().version == "v1"


@pytest.mark.asyncio
async def test_report_must_come_from_the_promoted_artifact(tmp_path):
    reg = registry(tmp_path)
    cmp = good()
    other_path, other_digest = adapter(tmp_path, "other", b"other weights")
    cmp.candidate_report.model_artifact_sha256 = other_digest
    with pytest.raises(PromotionControlError, match="not produced from this adapter"):
        await promote(reg, tmp_path, cmp=cmp, evaluated=False)


@pytest.mark.asyncio
async def test_champion_report_must_come_from_the_active_adapter(tmp_path):
    reg = registry(tmp_path)
    await promote(reg, tmp_path)
    cmp = compare(report("cand", 0.80), report("cand3", 0.90))
    path, digest = adapter(tmp_path, "cand3x", b"w3")
    cmp.candidate_report.model_artifact_sha256 = digest
    cmp.champion_report.model_artifact_sha256 = "f" * 64
    with pytest.raises(PromotionControlError, match="active champion's adapter"):
        await promote(reg, tmp_path, cmp=cmp, evaluated=False, adapter_path=path, adapter_hash=digest)


@pytest.mark.asyncio
async def test_symlink_in_adapter_is_refused(tmp_path):
    path, _ = adapter(tmp_path, "linked", b"w")
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"x")
    try:
        (Path(path) / "extra.bin").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    with pytest.raises(ArtifactIntegrityError, match="symlink"):
        artifact_sha256(path)


def test_no_runtime_path_calls_promotion():
    """Only an explicit caller with an approver can promote; scheduler and learning code never do."""
    root = Path(__file__).resolve().parents[2] / "src" / "nova"
    callers = [p.relative_to(root).as_posix() for p in root.rglob("*.py")
               if "promote_candidate(" in p.read_text(encoding="utf-8")]
    assert callers == ["training/model_registry.py"]


@pytest.mark.asyncio
@pytest.mark.parametrize("tampered", ["adapter_model.safetensors", "adapter_config.json"])
async def test_rollback_refuses_tampered_target_and_records_failure(tmp_path, tampered):
    reg = registry(tmp_path)
    v2 = await promote(reg, tmp_path)
    await promote(reg, tmp_path, cmp=compare(report("cand", 0.80), report("cand3", 0.90)))
    (Path(v2.adapter_path) / tampered).write_bytes(b"tampered")
    with pytest.raises(ArtifactIntegrityError, match="does not match"):
        reg.rollback(reason="canary regression")
    reopened = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")
    assert reopened.get_active_champion().version == "v3"
    last = reopened.get_rollback_history()[-1]
    assert last.success is False and last.to_version == "v2"


# ---------------------------------------------------------------- interrupted writes

class Boom(RuntimeError):
    pass


def _fail_on(monkeypatch, reg: ModelRegistry, method: str, call: int):
    original = getattr(reg, method)
    calls = {"n": 0}

    def wrapper(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == call:
            raise Boom(f"injected failure in {method} call {call}")
        return original(*args, **kwargs)

    monkeypatch.setattr(reg, method, wrapper)


def _reopen(tmp_path: Path) -> ModelRegistry:
    return ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion",
                         evidence_verifier=isolated_test_evidence)


def _pointer(tmp_path: Path) -> str:
    return json.loads((tmp_path / "champion" / "active_champion.json").read_text(encoding="utf-8"))["active_version"]


@pytest.mark.asyncio
@pytest.mark.parametrize("method,call", [("_save_manifest", 1), ("_save_manifest", 2),
                                         ("_update_pointer_file", 1), ("_save_manifest", 3)])
async def test_interrupted_promotion_keeps_previous_champion(tmp_path, monkeypatch, method, call):
    """Writes: canary mark (save 1), journal (save 2), pointer, final manifest (save 3).
    Any failure leaves v1 the one active model."""
    reg = registry(tmp_path)
    _fail_on(monkeypatch, reg, method, call)
    with pytest.raises(Boom):
        await promote(reg, tmp_path)
    reopened = _reopen(tmp_path)
    assert reopened.get_active_champion().version == "v1"
    assert _pointer(tmp_path) == "v1"
    assert all(v.status != ChampionStatus.ACTIVE for v in reopened.list_versions() if v.version != "v1")


@pytest.mark.asyncio
async def test_crash_after_pointer_write_fails_closed_then_repairs_to_previous(tmp_path, monkeypatch):
    """Simulate a process kill: the pointer already names v2, the manifest still holds the journal."""
    reg = registry(tmp_path)
    _fail_on(monkeypatch, reg, "_save_manifest", 3)
    monkeypatch.setattr(reg, "_revert_activation", lambda *a, **k: (_ for _ in ()).throw(Boom("killed")))
    with pytest.raises(Boom):
        await promote(reg, tmp_path)
    assert _pointer(tmp_path) == "v2"
    with pytest.raises(RegistryCorruptionError, match="interrupted"):
        _reopen(tmp_path)
    # Construction refuses while the journal is pending; repair mode only allows repair_pointer().
    repairer = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion", repair=True)
    repairer.repair_pointer()
    reopened = _reopen(tmp_path)
    assert reopened.get_active_champion().version == "v1" and _pointer(tmp_path) == "v1"
    assert reopened.get_version("v2").status == ChampionStatus.ARCHIVED
    assert reopened.get_rollback_history()[-1].triggered_by == "registry_recovery"


@pytest.mark.asyncio
@pytest.mark.parametrize("method,call", [("_update_pointer_file", 1), ("_save_manifest", 1), ("_save_manifest", 2)])
async def test_interrupted_rollback_keeps_current_champion(tmp_path, monkeypatch, method, call):
    reg = registry(tmp_path)
    await promote(reg, tmp_path)
    _fail_on(monkeypatch, reg, method, call)
    with pytest.raises(Boom):
        reg.rollback(reason="canary regression")
    reopened = _reopen(tmp_path)
    assert reopened.get_active_champion().version == "v2" and _pointer(tmp_path) == "v2"
    assert reopened.get_version("v1").status == ChampionStatus.PREVIOUS
    assert not any(e.success for e in reopened.get_rollback_history())
    assert reopened.rollback(reason="retry").version == "v1"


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


def test_repair_pointer_rewrites_from_manifest_in_a_fresh_process(tmp_path):
    registry(tmp_path)
    pointer = tmp_path / "champion" / "active_champion.json"
    pointer.write_text(json.dumps({"active_version": "v9", "model_id": "x"}), encoding="utf-8")
    with pytest.raises(RegistryCorruptionError):
        ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")
    fresh = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion", repair=True)
    with pytest.raises(RegistryCorruptionError):
        fresh.rollback()  # repair mode does not skip verification for mutations
    repaired = fresh.repair_pointer()
    assert repaired.active_version == "v1"
    assert ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")


@pytest.mark.asyncio
async def test_canary_left_by_crash_is_cleared(tmp_path):
    reg = registry(tmp_path)
    manifest = tmp_path / "registry" / "registry_manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["canary_version"] = "v2"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    reopened = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion",
                             evidence_verifier=isolated_test_evidence)
    v2 = await promote(reopened, tmp_path)
    assert v2.version == "v2"
    assert json.loads(manifest.read_text(encoding="utf-8"))["canary_version"] is None


def test_initial_champion_only_once(tmp_path):
    reg = registry(tmp_path)
    with pytest.raises(ModelRegistryError, match="only be registered once"):
        reg.register_initial_champion(model_id="again", base_model_name_or_path="base", overall_score=0.5)


@pytest.mark.asyncio
async def test_interrupted_candidate_never_a_rollback_target(tmp_path, monkeypatch):
    reg = registry(tmp_path)
    _fail_on(monkeypatch, reg, "_save_manifest", 3)
    with pytest.raises(Boom):
        await promote(reg, tmp_path)
    reopened = _reopen(tmp_path)
    with pytest.raises(ModelRegistryError):
        reopened.rollback(to_version="v2", allow_rolled_back=True)
    assert _pointer(tmp_path) == "v1"


@pytest.mark.asyncio
async def test_rollback_has_no_post_commit_write(tmp_path, monkeypatch):
    reg = registry(tmp_path)
    await promote(reg, tmp_path)
    _fail_on(monkeypatch, reg, "_save_manifest", 3)
    assert reg.rollback().version == "v1"
    event = _reopen(tmp_path).get_rollback_history()[-1]
    assert event.success and "activation_pending" not in event.metadata


@pytest.mark.parametrize("damage", [
    {"from": None}, {"from": "missing"}, {"to": "missing"}, {"to": "v2"},
    {"kind": "unexpected"}, {"to_status": "ACTIVE"}, {"to_status": None}, None,
])
@pytest.mark.asyncio
async def test_repair_rejects_damaged_journal_without_writes(tmp_path, damage):
    reg = registry(tmp_path)
    await promote(reg, tmp_path)
    data = json.loads(reg.manifest_file.read_bytes())
    if damage is None:
        data = {"pending_activation": {"kind": "promotion", "from": "v1", "to": "v2"}}
    else:
        data["pending_activation"] = {
            "kind": "rollback", "from": "v2", "to": "v1", "to_status": "PREVIOUS", **damage,
        }
    reg.manifest_file.write_text(json.dumps(data), encoding="utf-8")
    before = (reg.manifest_file.read_bytes(), reg.pointer_file.read_bytes())
    with pytest.raises(RegistryCorruptionError):
        ModelRegistry(reg.registry_dir, reg.champion_dir, repair=True).repair_pointer()
    assert (reg.manifest_file.read_bytes(), reg.pointer_file.read_bytes()) == before


@pytest.mark.asyncio
async def test_repair_restores_interrupted_rollback(tmp_path, monkeypatch):
    reg = registry(tmp_path)
    await promote(reg, tmp_path)
    _fail_on(monkeypatch, reg, "_save_manifest", 2)
    monkeypatch.setattr(reg, "_revert_activation", lambda *args: None)
    with pytest.raises(Boom):
        reg.rollback()
    assert _pointer(tmp_path) == "v1"
    ModelRegistry(reg.registry_dir, reg.champion_dir, repair=True).repair_pointer()
    assert _pointer(tmp_path) == _reopen(tmp_path).get_active_champion().version == "v2"
