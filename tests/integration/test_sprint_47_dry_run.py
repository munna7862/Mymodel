"""Offline rehearsal of the scheduler, staged adapter registration and evidence audit."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from experiments.adapter import evaluate, evidence
from nova.evaluation.run_record import PINNED_BASE, RunRecordError
from nova.scheduler import training_scheduler as scheduler
from nova.scheduler.interrupt_handler import TrainingInterruptHandler
from nova.scheduler.learning_gate import ConsentStore, CycleLedger
from nova.scheduler.resource_manager import ResourceDecision, ResourceGovernor, ResourceState
from nova.scheduler.training_scheduler import TrainingSchedulerState as State
from nova.training.adapter_registry import CandidateAdapterRegistry, CandidateStatus
from nova.training.candidate_collector import EligibleSource
from nova.training.model_registry import (
    EvidenceNotVerifiedError,
    ModelRegistry,
    PromotionControlError,
    artifact_sha256,
)
from nova.training.promotion import PromotionEngine
from tests.unit.test_sprint_41_independent_evaluation import ROWS, adapter_dir, run
from tests.unit.test_sprint_42_promotion_controls import compare, report
from tests.unit.test_training_scheduler import create_sample

BASE = "HuggingFaceTB/SmolLM2-135M-Instruct"


def _repo_outputs():
    root = Path(__file__).resolve().parents[2]
    snapshot = {}
    for directory in (root / "models", root / "runs"):
        if directory.exists():
            for path in (directory, *directory.rglob("*")):
                info = path.lstat()
                snapshot[path] = (info.st_size, info.st_mtime_ns)
    return snapshot


@pytest.mark.asyncio
async def test_offline_learning_dry_run(tmp_path, monkeypatch):
    before = _repo_outputs()
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "evidence"
    evidence.export(dataset)
    champion = tmp_path / "champion"
    registry = ModelRegistry(tmp_path / "registry", champion)
    registry.register_initial_champion("base", BASE, overall_score=0.5)
    protected = (registry.pointer_file, registry.manifest_file)
    original = [path.read_bytes() for path in protected]

    # The scheduler writes to staging. CandidateAdapterRegistry copies to its own root.
    staging = tmp_path / "staging"
    candidates = tmp_path / "candidates"
    config = scheduler.TrainingSchedulerConfig(
        base_model_name_or_path=BASE, min_curated_samples=3, max_training_steps=1,
        checkpoint_interval=1, candidates_dir=str(staging), champion_dir=str(champion),
        consent_path=str(tmp_path / "consent.json"), ledger_path=str(tmp_path / "ledger.jsonl"),
        heldout_dataset_dir=str(dataset),
    )
    consent = ConsentStore(config.consent_path)
    ledger = CycleLedger(config.ledger_path)
    governor = Mock(spec=ResourceGovernor)
    governor.evaluate.return_value = ResourceDecision(
        state=ResourceState.READY, is_eligible=True, should_pause=False, reasons=[], metrics={},
    )
    trained = []

    class FixtureTrainer:
        current_step = 0

        def __init__(self, config, candidate_id, output_dir):
            self.config = config
            self.candidate_id = candidate_id
            self.output = Path(output_dir)

        def train(self, dataset_samples, should_stop, interrupt_callback):
            assert not should_stop()
            trained.append(dataset_samples)
            self.output.mkdir(parents=True, exist_ok=True)
            adapter_dir(self.output, self.candidate_id, payload=b"synthetic adapter")
            self.current_step = 1
            return scheduler.TrainingRunManifest(
                run_id="fixture", status="COMPLETED", candidate_id=self.candidate_id,
                created_at_utc="2026-12-20T18:00:00Z", dataset_name_or_path="synthetic",
                base_model_name_or_path=self.config.base_model_name_or_path,
                base_model_revision=PINNED_BASE["revision"], config=self.config.model_dump(),
                sample_count=len(dataset_samples),
            )

    monkeypatch.setattr(scheduler, "QLoRATrainer", FixtureTrainer)
    rows = [create_sample(i).model_copy(update={"is_synthetic": True}) for i in range(1, 5)]
    rows[-1] = rows[-1].model_copy(update={"input_text": ROWS["test_ood"][0].prompt()})

    def cycle():
        # Reopen persisted consent, ledger and candidate index on each attempt.
        runner = scheduler.TrainingScheduler(
            config=config, governor=governor, registry=CandidateAdapterRegistry(candidates, champion),
            interrupt_handler=TrainingInterruptHandler(cuda_reclaim_hook=lambda: None),
        )
        return runner.run_cycle(candidate_samples_override=rows)

    off = cycle()
    assert off.state == State.DISABLED and "no consent" in off.reasons[0]
    governor.evaluate.assert_not_called()
    assert not trained and not ledger.entries()

    grant = consent.grant("fixture", 1, [EligibleSource.VERIFIED_CORRECTION],
                          allow_synthetic=True, max_cycles_per_day=1)
    result = cycle()
    assert result.state == State.COMPLETED, result.error_message
    assert result.consent_id == grant.consent_id and result.steps_completed == 1
    assert result.dropped_samples == {"mentions a held-out benchmark entity": 1}
    assert len(trained) == 1
    assert [row["prompt"] for row in trained[0]] == [row.input_text for row in rows[:3]]
    assert "hash_0004" not in result.lineage_hashes

    candidate = CandidateAdapterRegistry(candidates, champion).get_candidate(result.candidate_id)
    assert candidate.status == CandidateStatus.REGISTERED
    assert candidate.base_model_name_or_path == BASE
    assert candidate.base_model_revision == PINNED_BASE["revision"]
    artifact = Path(candidate.adapter_dir)
    assert artifact == candidates / candidate.candidate_id
    evaluate.require_adapter_shape(artifact)
    digest = artifact_sha256(artifact)
    assert digest == artifact_sha256(staging / candidate.candidate_id)

    # The importer verifies fixture consistency. The caller supplies the candidate binding.
    record = run(adapter=digest)
    assert record["base"] == PINNED_BASE and record["adapter_sha256"] == digest
    path = tmp_path / "run.json"
    evaluate.write_record(record, path)
    imported = registry.import_evaluation(path, dataset, candidate.candidate_id)
    assert imported.model_name == candidate.candidate_id and imported.model_artifact_sha256 == digest
    registry.verify_report_record(imported)
    other = artifact_sha256(adapter_dir(tmp_path, "other", payload=b"different adapter"))
    assert other != digest
    other_path = tmp_path / "other.json"
    evaluate.write_record(run(adapter=other), other_path)
    different = registry.import_evaluation(other_path, dataset, candidate.candidate_id)
    assert different.model_artifact_sha256 != digest
    with pytest.raises(RunRecordError, match="differs"):
        registry.verify_report_record(different.model_copy(update={"model_artifact_sha256": digest}))

    with pytest.raises(EvidenceNotVerifiedError, match="activation is disabled"):
        registry.evidence_verifier(imported)
    # Separate policy-passing scorecards reach the public activation guard.
    comparison = compare(report("base", 0.80), report(candidate.candidate_id, 0.90))
    comparison.candidate_report.model_artifact_sha256 = digest
    decision = PromotionEngine().evaluate(comparison)
    assert decision.is_promoted
    with pytest.raises(PromotionControlError, match="activation is disabled"):
        await registry.promote_candidate(
            candidate.candidate_id, BASE, comparison, decision,
            adapter_path=str(artifact), adapter_hash=digest, approved_by="fixture",
        )

    capped = cycle()
    assert capped.state == State.ABORTED and "CAP: 1 of 1" in capped.reasons[-1]
    audit = ledger.entries()
    assert [entry["type"] for entry in audit] == ["claim", "training_start", "outcome", "outcome"]
    assert audit[0]["attempt_id"] == result.attempt_id
    assert audit[2]["registered"] and audit[2]["candidate_id"] == candidate.candidate_id
    assert audit[-1]["reasons"] == capped.reasons and not audit[-1]["registered"]
    consent.revoke()
    revoked = cycle()
    assert revoked.state == State.DISABLED and "revoked" in revoked.reasons[0]
    assert ledger.entries() == audit and len(trained) == 1
    assert CandidateAdapterRegistry(candidates, champion).list_candidates() == [candidate]
    assert registry.get_active_champion().model_id == "base"
    assert [path.read_bytes() for path in protected] == original
    for output in (registry.records_dir, registry.manifest_file, registry.pointer_file, artifact,
                   ledger.path, consent.path, staging, dataset):
        assert output.resolve().is_relative_to(tmp_path.resolve())
    assert all(path.resolve().is_relative_to(tmp_path.resolve()) for path in tmp_path.rglob("*"))
    assert _repo_outputs() == before
