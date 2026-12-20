"""Sprint 43: the learning loop runs only with explicit, current, scoped consent, and never promotes."""

import ast
import datetime
import json
import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from nova.cli.main import main as cli
from nova.scheduler import training_scheduler as ts
from nova.scheduler.interrupt_handler import TrainingInterruptHandler
from nova.scheduler.learning_gate import (
    ConsentStore,
    CycleCapReached,
    CycleLedger,
    HeldOutGuard,
    LearningConsent,
)
from nova.scheduler.resource_manager import ResourceDecision, ResourceGovernor, ResourceState
from nova.scheduler.training_scheduler import TrainingScheduler, TrainingSchedulerConfig, TrainingSchedulerState
from nova.training.adapter_registry import CandidateAdapterRegistry
from nova.training.candidate_collector import EligibleSource
from tests.unit.test_training_scheduler import create_sample

NOW = datetime.datetime.now(datetime.timezone.utc)


def governor():
    gov = MagicMock(spec=ResourceGovernor)
    gov.evaluate.return_value = ResourceDecision(state=ResourceState.READY, is_eligible=True,
                                                 should_pause=False, reasons=[], metrics={})
    return gov


@pytest.fixture
def env(tmp_path, heldout_dataset):
    paths = {
        "consent_path": str(tmp_path / "learning" / "consent.json"),
        "ledger_path": str(tmp_path / "learning" / "ledger.jsonl"),
        "heldout_dataset_dir": str(heldout_dataset),
    }
    (tmp_path / "candidates").mkdir()
    (tmp_path / "champion").mkdir()
    (tmp_path / "champion" / "adapter_config.json").write_text("{}")
    config = TrainingSchedulerConfig(min_curated_samples=3, max_training_steps=6, checkpoint_interval=3,
                                     candidates_dir=str(tmp_path / "candidates"),
                                     champion_dir=str(tmp_path / "champion"), **paths)
    store = ConsentStore(paths["consent_path"])
    ledger = CycleLedger(paths["ledger_path"])

    def make(**kwargs):
        registry = CandidateAdapterRegistry(base_dir=tmp_path / "candidates", champion_dir=tmp_path / "champion")
        gov = kwargs.pop("gov", governor())
        sched = TrainingScheduler(config=kwargs.pop("config", config), governor=gov, registry=registry,
                                  interrupt_handler=TrainingInterruptHandler(latency_budget_ms=2500.0), **kwargs)
        return sched, registry, gov

    return {"store": store, "ledger": ledger, "make": make, "config": config, "paths": paths,
            "dataset": heldout_dataset}


def samples(n=3, **kw):
    return [create_sample(i) for i in range(1, n + 1)]


def grant(env, **kw):
    args = dict(max_cycles_per_day=5)
    args.update(kw)
    return env["store"].grant("Munna", 1, [EligibleSource.VERIFIED_CORRECTION], **args)


# ---------------------------------------------------------------- off unless opted in

def test_no_consent_means_disabled_before_anything_runs(env):
    sched, registry, gov = env["make"]()
    result = sched.run_cycle(candidate_samples_override=samples())
    assert result.state == TrainingSchedulerState.DISABLED
    assert "no consent" in result.reasons[0]
    gov.evaluate.assert_not_called()
    assert registry.list_candidates() == [] and env["ledger"].entries() == []


@pytest.mark.parametrize("payload", ["{not json", "{}", json.dumps({"consent_id": "x"})])
def test_malformed_consent_is_off(env, payload):
    Path(env["paths"]["consent_path"]).parent.mkdir(parents=True, exist_ok=True)
    Path(env["paths"]["consent_path"]).write_text(payload)
    assert env["make"]()[0].run_cycle(candidate_samples_override=samples()).state == TrainingSchedulerState.DISABLED


def _write(env, **over):
    base = dict(consent_id="a" * 32, version=1, granted_by="Munna", granted_at_utc=NOW - datetime.timedelta(hours=1),
                expires_at_utc=NOW + datetime.timedelta(hours=1), allowed_sources=["VERIFIED_CORRECTION"],
                max_cycles_per_day=3)
    base.update(over)
    path = Path(env["paths"]["consent_path"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json.loads(LearningConsent(**base).model_dump_json())))


@pytest.mark.parametrize("over,reason", [
    (dict(expires_at_utc=NOW - datetime.timedelta(seconds=1)), "expired"),
    (dict(granted_at_utc=NOW + datetime.timedelta(minutes=5), expires_at_utc=NOW + datetime.timedelta(hours=2)),
     "not yet active"),
    (dict(revoked=True, revoked_at_utc=NOW), "revoked"),
    (dict(granted_at_utc=NOW - datetime.timedelta(days=1), expires_at_utc=NOW + datetime.timedelta(days=7)),
     "7-day maximum"),
])
def test_invalid_consents_are_off(env, over, reason):
    _write(env, **over)
    result = env["make"]()[0].run_cycle(candidate_samples_override=samples())
    assert result.state == TrainingSchedulerState.DISABLED and reason in result.reasons[0]


def test_expiry_boundary_is_exclusive(env):
    _write(env)
    consent, _ = env["store"].read()
    assert consent.problem(consent.expires_at_utc) == "consent has expired"
    assert consent.problem(consent.expires_at_utc - datetime.timedelta(microseconds=1)) is None


def test_grant_limits_and_versions(env):
    with pytest.raises(ValueError):
        env["store"].grant("Munna", 8, [EligibleSource.VERIFIED_CORRECTION])
    with pytest.raises(ValueError):
        env["store"].grant("   ", 1, [EligibleSource.VERIFIED_CORRECTION])
    first = grant(env)
    second = grant(env)
    assert second.version == first.version + 1 and second.consent_id != first.consent_id
    assert env["store"].revoke().version == second.version + 1


def test_missing_or_tampered_heldout_benchmark_is_off(env, tmp_path):
    grant(env)
    config = env["config"].model_copy(update={"heldout_dataset_dir": None})
    assert env["make"](config=config)[0].run_cycle(candidate_samples_override=samples()).state == \
        TrainingSchedulerState.DISABLED
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "test_iid.json").write_text("[]")
    (broken / "test_ood.json").write_text("[]")
    config = env["config"].model_copy(update={"heldout_dataset_dir": str(broken)})
    result = env["make"](config=config)[0].run_cycle(candidate_samples_override=samples())
    assert result.state == TrainingSchedulerState.DISABLED and "could not be verified" in result.reasons[0]


# ---------------------------------------------------------------- consented run, scope and guard

def test_consented_cycle_registers_and_audits_without_text(env):
    consent = grant(env)
    sched, registry, _ = env["make"]()
    result = sched.run_cycle(candidate_samples_override=samples())
    assert result.state == TrainingSchedulerState.COMPLETED
    assert (result.consent_id, result.consent_version) == (consent.consent_id, consent.version)
    entries = env["ledger"].entries()
    assert [e["type"] for e in entries] == ["claim", "training_start", "outcome"]
    assert entries[1]["consent_id"] == consent.consent_id and entries[1]["candidate_id"] == result.candidate_id
    outcome = entries[-1]
    assert outcome["registered"] is True and outcome["lineage_hashes"] == ["hash_0001", "hash_0002", "hash_0003"]
    assert "Explain concept" not in json.dumps(entries)


def test_out_of_scope_and_synthetic_samples_are_dropped(env):
    grant(env)
    other = create_sample(9).model_copy(update={"source_type": EligibleSource.CONVERSATION})
    synthetic = create_sample(8).model_copy(update={"is_synthetic": True})
    result = env["make"]()[0].run_cycle(candidate_samples_override=samples() + [other, synthetic])
    assert result.state == TrainingSchedulerState.COMPLETED
    assert result.dropped_samples == {"source CONVERSATION is not in the consent": 1,
                                      "synthetic samples are not in the consent": 1}


def test_heldout_entities_are_kept_out_of_training(env):
    grant(env)
    row = json.loads((env["dataset"] / "test_ood.json").read_bytes())[0]
    leaked = create_sample(7).model_copy(update={"target_text": f"{row['entity']} has 4 docks."})
    result = env["make"]()[0].run_cycle(candidate_samples_override=samples() + [leaked])
    assert result.dropped_samples == {"mentions a held-out benchmark entity": 1}
    assert "hash_0007" not in result.lineage_hashes
    guard = HeldOutGuard(env["dataset"])
    assert guard.problem_text("unrelated text about docks") is None


# ---------------------------------------------------------------- re-checks at every boundary

def test_revoked_between_curation_and_training(env, monkeypatch):
    grant(env)
    sched, registry, _ = env["make"]()
    original = sched.quality_gate.evaluate

    def evaluate_then_revoke(sample):
        env["store"].revoke()
        return original(sample)

    monkeypatch.setattr(sched.quality_gate, "evaluate", evaluate_then_revoke)
    result = sched.run_cycle(candidate_samples_override=samples())
    assert result.state == TrainingSchedulerState.ABORTED and "before training" in result.reasons[-1]
    assert registry.list_candidates() == [] and result.attempt_id is None


def test_replaced_consent_mid_training_stops_and_registers_nothing(env, monkeypatch):
    grant(env)
    sched, registry, _ = env["make"]()
    original = ts.QLoRATrainer.save_checkpoint

    def checkpoint_then_regrant(self, step, *args, **kwargs):
        out = original(self, step, *args, **kwargs)
        if step == 3:
            grant(env)  # a new grant is a different consent, even if it allows the same things
        return out

    monkeypatch.setattr(ts.QLoRATrainer, "save_checkpoint", checkpoint_then_regrant)
    result = sched.run_cycle(candidate_samples_override=samples())
    assert result.state == TrainingSchedulerState.ABORTED and "during training" in result.reasons[-1]
    assert result.steps_completed < 6 and registry.list_candidates() == []


def test_revoked_after_final_step_registers_nothing(env, monkeypatch):
    grant(env)
    sched, registry, _ = env["make"]()
    original = ts.QLoRATrainer.train

    def train_then_revoke(self, *args, **kwargs):
        out = original(self, *args, **kwargs)
        env["store"].revoke()
        return out

    monkeypatch.setattr(ts.QLoRATrainer, "train", train_then_revoke)
    result = sched.run_cycle(candidate_samples_override=samples())
    assert result.steps_completed == 6
    assert result.state == TrainingSchedulerState.ABORTED and "after training" in result.reasons[-1]
    assert registry.list_candidates() == []
    assert env["ledger"].entries()[-1]["registered"] is False


# ---------------------------------------------------------------- daily cap, restarts and concurrency

def test_cap_is_counted_before_training_and_survives_restart(env):
    grant(env, max_cycles_per_day=1)
    first = env["make"]()[0].run_cycle(candidate_samples_override=samples())
    assert first.state == TrainingSchedulerState.COMPLETED
    restarted = env["make"]()[0]  # a new process reads the same ledger
    second = restarted.run_cycle(candidate_samples_override=samples())
    assert second.state == TrainingSchedulerState.ABORTED and "1 of 1" in second.reasons[-1]


def test_failed_training_still_counts(env, monkeypatch):
    grant(env, max_cycles_per_day=1)

    def boom(self, *a, **k):
        raise RuntimeError("GPU fell over")

    monkeypatch.setattr(ts.QLoRATrainer, "train", boom)
    assert env["make"]()[0].run_cycle(candidate_samples_override=samples()).state == TrainingSchedulerState.FAILED
    monkeypatch.undo()
    assert env["make"]()[0].run_cycle(candidate_samples_override=samples()).state == TrainingSchedulerState.ABORTED


def test_cap_window_is_rolling_24_hours(env):
    consent = grant(env, max_cycles_per_day=1)
    ledger = env["ledger"]
    ledger._append({"type": "claim", "attempt_id": "old", "consent_id": consent.consent_id,
                    "consent_version": consent.version,
                    "at_utc": (NOW - datetime.timedelta(hours=25)).isoformat()})
    assert ledger.claim(consent)
    with pytest.raises(CycleCapReached):
        ledger.claim(consent)


def test_concurrent_claims_never_exceed_cap(env):
    consent = grant(env, max_cycles_per_day=2)
    ledger = CycleLedger(env["paths"]["ledger_path"], lock_timeout_s=10)
    wins, losses = [], []

    def worker():
        try:
            wins.append(ledger.claim(consent))
        except CycleCapReached:
            losses.append(1)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(wins) == 2 and len(losses) == 6


def test_second_scheduler_while_one_runs_is_refused(env):
    grant(env)
    Path(env["paths"]["ledger_path"]).parent.mkdir(parents=True, exist_ok=True)
    env["ledger"].begin_cycle()
    try:
        result = env["make"]()[0].run_cycle(candidate_samples_override=samples())
        assert result.state == TrainingSchedulerState.ABORTED and "BUSY" in result.reasons[0]
    finally:
        env["ledger"].end_cycle()


def test_resume_is_gated_like_a_new_cycle(env):
    grant(env)
    sched, registry, _ = env["make"]()
    sched.interrupt_handler.request_interrupt("USER_ACTIVITY")
    paused = sched.run_cycle(candidate_samples_override=samples())
    env["store"].revoke()
    data = [{"prompt": s.input_text, "completion": s.target_text, "source_type": s.source_type.value,
             "lineage_hash": s.provenance.lineage_hash} for s in samples()]
    resumed = sched.resume_training(candidate_id=paused.candidate_id, dataset_samples=data)
    assert resumed.state == TrainingSchedulerState.DISABLED
    assert registry.list_candidates() == []


# ---------------------------------------------------------------- never promotes, CLI

def test_scheduler_and_gate_cannot_promote_or_reach_the_network():
    root = Path(ts.__file__).resolve().parent
    for name in ("training_scheduler.py", "learning_gate.py"):
        tree = ast.parse((root / name).read_text(encoding="utf-8"))
        imported = {getattr(n, "module", None) or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not any(m.startswith(("nova.training.model_registry", "nova.training.promotion", "httpx",
                                     "requests", "nova.scraping", "nova.search")) for m in imported)
        assert "promote" not in (root / name).read_text(encoding="utf-8").replace("promoted", "")


def test_cli_enable_needs_confirmation_and_status_is_read_only(env, tmp_path, monkeypatch, capsys):
    consent = env["paths"]["consent_path"]
    monkeypatch.setattr("builtins.input", lambda prompt="": "no")
    assert cli(["learning", "enable", "--by", "Munna", "--sources", "VERIFIED_CORRECTION",
                "--consent-path", consent]) == 1
    assert not Path(consent).exists()
    assert cli(["learning", "enable", "--by", "Munna", "--days", "8", "--sources", "VERIFIED_CORRECTION",
                "--consent-path", consent, "--yes"]) == 1
    assert cli(["learning", "enable", "--by", "Munna", "--sources", "VERIFIED_CORRECTION",
                "--consent-path", consent, "--yes"]) == 0
    before = sorted(p.name for p in (tmp_path / "learning").iterdir())
    capsys.readouterr()
    assert cli(["learning", "status", "--consent-path", consent, "--ledger-path",
                env["paths"]["ledger_path"], "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["enabled"] is True and status["consent"]["granted_by"] == "Munna"
    assert sorted(p.name for p in (tmp_path / "learning").iterdir()) == before
    assert cli(["learning", "disable", "--consent-path", consent]) == 0
    assert env["store"].check()[0] is None


# ---------------------------------------------------------------- Kira's review of ce74d36

def _pause(env, sched):
    sched.interrupt_handler.request_interrupt("USER_ACTIVITY")
    paused = sched.run_cycle(candidate_samples_override=samples())
    assert paused.state == TrainingSchedulerState.PAUSED
    return paused


def _rows(n=3):
    return [{"prompt": s.input_text, "completion": s.target_text, "source_type": s.source_type.value,
             "lineage_hash": s.provenance.lineage_hash} for s in samples(n)]


def test_resume_refuses_changed_content_under_the_same_lineage_id(env):
    grant(env)
    sched, registry, _ = env["make"]()
    paused = _pause(env, sched)
    rows = _rows()
    rows[0] = {**rows[0], "completion": rows[0]["completion"] + " Edited after the pause."}
    result = sched.resume_training(candidate_id=paused.candidate_id, dataset_samples=rows)
    assert result.dropped_samples == {"not an unchanged input of the paused run": 1}
    assert result.samples_passed_gate == 2


def test_training_start_records_digests_not_text(env):
    grant(env)
    sched, _, _ = env["make"]()
    sched.run_cycle(candidate_samples_override=samples())
    start = next(e for e in env["ledger"].entries() if e["type"] == "training_start")
    assert len(start["row_digests"]) == 3 and "Explain concept" not in json.dumps(start)


def test_resume_under_a_new_grant_is_refused(env):
    env["store"].grant("Munna", 1, list(EligibleSource), allow_synthetic=True, max_cycles_per_day=5)
    sched, registry, _ = env["make"]()
    paused = _pause(env, sched)
    env["store"].revoke()
    grant(env)  # narrower, non-synthetic grant
    result = sched.resume_training(candidate_id=paused.candidate_id, dataset_samples=_rows())
    assert result.state == TrainingSchedulerState.ABORTED and "PROVENANCE" in result.reasons[0]
    assert registry.list_candidates() == []


def test_resume_without_provenance_is_refused(env, tmp_path):
    grant(env)
    sched, registry, _ = env["make"]()
    stray = tmp_path / "candidates" / "candidate_stray" / "checkpoint-3"
    stray.mkdir(parents=True)
    result = sched.resume_training(candidate_id="candidate_stray", dataset_samples=_rows())
    assert result.state == TrainingSchedulerState.ABORTED and "PROVENANCE" in result.reasons[0]


def test_resume_only_uses_the_paused_runs_inputs(env):
    grant(env)
    sched, registry, _ = env["make"]()
    paused = _pause(env, sched)
    extra = create_sample(42)
    rows = _rows() + [{"prompt": extra.input_text, "completion": extra.target_text,
                       "source_type": extra.source_type.value, "lineage_hash": extra.provenance.lineage_hash}]
    result = sched.resume_training(candidate_id=paused.candidate_id, dataset_samples=rows)
    assert result.state == TrainingSchedulerState.COMPLETED
    assert result.dropped_samples == {"not an unchanged input of the paused run": 1}
    assert "hash_0042" not in result.lineage_hashes


def test_revocation_waits_for_an_in_progress_registration(env, monkeypatch):
    """Ordering 1: registration holds the consent lock, so a revoke issued meanwhile lands after it."""
    grant(env)
    sched, registry, _ = env["make"]()
    original = registry.register_candidate
    state = {}

    def register_while_someone_revokes(*args, **kwargs):
        revoker = threading.Thread(target=env["store"].revoke)
        revoker.start()
        revoker.join(timeout=0.3)
        state["revoke_finished_during_registration"] = not revoker.is_alive()
        meta = original(*args, **kwargs)
        state["thread"] = revoker
        return meta

    monkeypatch.setattr(registry, "register_candidate", register_while_someone_revokes)
    result = sched.run_cycle(candidate_samples_override=samples())
    state["thread"].join(timeout=5)
    assert state["revoke_finished_during_registration"] is False
    assert result.state == TrainingSchedulerState.COMPLETED
    assert env["store"].check()[0] is None  # the revoke completed right after


def test_concurrent_grants_and_revokes_leave_one_valid_file(env):
    grant(env)  # start from a consent so every revoke writes a new version
    failures = []

    def flip(i):
        try:
            if i % 2:
                env["store"].revoke()
            else:
                grant(env)
        except Exception as e:  # surface thread failures instead of losing them
            failures.append(repr(e))

    threads = [threading.Thread(target=flip, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert failures == []
    consent, problem = env["store"].read()
    assert consent is not None and problem is None
    folder = Path(env["paths"]["consent_path"]).parent
    assert not [p for p in folder.iterdir() if p.name.endswith((".staging", ".lock"))]
    assert consent.version == 13  # 1 initial grant + 12 writes, none lost


def test_ledger_failure_still_clears_the_running_marker(env, monkeypatch):
    grant(env)
    sched, _, _ = env["make"]()

    def broken(**fields):
        raise OSError("disk full")

    monkeypatch.setattr(sched.learning_gate.ledger, "record_outcome", broken)
    with pytest.raises(OSError):
        sched.run_cycle(candidate_samples_override=samples())
    assert not Path(env["paths"]["ledger_path"] + ".running").exists()


def test_lock_being_deleted_on_windows_is_retried(env, monkeypatch):
    """On Windows, creating a lock file that another thread is deleting raises PermissionError."""
    import nova.scheduler.learning_gate as lg
    calls = {"n": 0}
    original_open = lg.os.open

    def flaky_open(path, flags, *args):
        if str(path).endswith(".lock") and calls["n"] < 2:
            calls["n"] += 1
            raise PermissionError(13, "Access is denied")
        return original_open(path, flags, *args)

    monkeypatch.setattr(lg.os, "open", flaky_open)
    assert grant(env).version == 1 and calls["n"] == 2
