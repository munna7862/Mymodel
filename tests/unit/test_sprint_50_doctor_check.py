"""Sprint 50: `nova doctor check` reports problems across NOVA's state and changes nothing."""

import json
import socket
from pathlib import Path

import pytest

from experiments.adapter import evaluate as harness
from nova.cli.main import main as cli
from nova.doctor_check import run_checks
from nova.locking import create_lock, guard_path
from nova.scheduler.learning_gate import ConsentStore, CycleLedger
from nova.training.candidate_collector import EligibleSource
from nova.training.model_registry import ModelRegistry
from tests.unit.test_sprint_41_independent_evaluation import run


def paths(tmp_path):
    return dict(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion",
                consent_path=tmp_path / "consent.json", ledger_path=tmp_path / "ledger.jsonl")


def args(tmp_path, *extra):
    p = paths(tmp_path)
    return ["doctor", "check", "--registry-dir", str(p["registry_dir"]), "--champion-dir", str(p["champion_dir"]),
            "--consent-path", str(p["consent_path"]), "--ledger-path", str(p["ledger_path"]), *extra]


def snapshot_tree(root: Path):
    return sorted((str(p.relative_to(root)), p.read_bytes() if p.is_file() else None) for p in root.rglob("*"))


def healthy(tmp_path, dataset):
    p = paths(tmp_path)
    reg = ModelRegistry(p["registry_dir"], p["champion_dir"])
    reg.register_initial_champion("base", "base", overall_score=0.5)
    record = run()
    path = tmp_path / "rec.json"
    harness.write_record(record, path)
    reg.import_evaluation(path, dataset, "base")
    ConsentStore(p["consent_path"]).grant("tester", 1, [EligibleSource.VERIFIED_CORRECTION])
    ledger = CycleLedger(p["ledger_path"])
    consent, _ = ConsentStore(p["consent_path"]).check()
    ledger.claim(consent)
    return reg, record


def problems(findings):
    return [f for f in findings if f.level == "problem"]


def test_empty_workspace_is_info_only_and_creates_nothing(tmp_path, capsys):
    assert cli(args(tmp_path)) == 0
    assert list(tmp_path.iterdir()) == []
    assert "[INFO] registry" in capsys.readouterr().out


def test_healthy_state_passes_and_changes_nothing(tmp_path, heldout_dataset, capsys):
    healthy(tmp_path, heldout_dataset)
    before = snapshot_tree(tmp_path)
    assert cli(args(tmp_path, "--dataset-dir", str(heldout_dataset))) == 0
    out = capsys.readouterr().out
    assert "[OK] registry" in out and "scores re-verified" in out and "learning is on" in out
    assert snapshot_tree(tmp_path) == before


def test_interrupted_activation_is_a_problem(tmp_path, heldout_dataset):
    reg, _ = healthy(tmp_path, heldout_dataset)
    reg.pointer_file.unlink()
    assert any(f.area == "registry" for f in problems(run_checks(**paths(tmp_path))))


def test_tampered_record_and_staging_leftover_are_problems(tmp_path, heldout_dataset):
    reg, record = healthy(tmp_path, heldout_dataset)
    stored = reg.records_dir / f"{record['run_id']}.json"
    body = json.loads(stored.read_text())
    body["scores"]["test_ood"] = body["scores"].get("test_ood")
    body["runtime"]["device"] = "cpu"
    stored.write_text(json.dumps(body))
    (reg.records_dir / ".x.json.staging").write_text("partial")
    found = problems(run_checks(**paths(tmp_path)))
    assert {f.area for f in found} == {"records"} and len(found) == 2


def test_withdrawn_profile_is_a_problem(tmp_path, heldout_dataset, monkeypatch):
    from nova.evaluation import run_record as rr
    from tests.unit.test_sprint_46_base_profiles import FAKE

    monkeypatch.setitem(rr.APPROVED_BASES, "fake-3b", FAKE)
    monkeypatch.setitem(harness.APPROVED_BASES, "fake-3b", FAKE)
    reg, _ = healthy(tmp_path, heldout_dataset)
    record = harness.evaluate("test_iid", lambda prompts: [[1.0, 0.0, 0.0]] * len(prompts), adapter_sha256=None,
                              runtime={"device": "cpu"}, choice_token_ids=FAKE["choice_token_ids"],
                              profile="fake-3b")
    path = tmp_path / "rec3b.json"
    harness.write_record(record, path)
    reg.import_evaluation(path, heldout_dataset, "cand")
    assert not problems(run_checks(**paths(tmp_path)))
    monkeypatch.delitem(rr.APPROVED_BASES, "fake-3b")
    found = problems(run_checks(**paths(tmp_path)))
    assert len(found) == 1 and "approved" in found[0].detail


def test_stale_lock_guard_and_running_marker_are_problems_live_lock_is_info(tmp_path, heldout_dataset):
    healthy(tmp_path, heldout_dataset)
    p = paths(tmp_path)
    running = p["ledger_path"].with_name("ledger.jsonl.running")
    running.write_text(json.dumps({"pid": 999999, "host": socket.gethostname(), "process_started": 1.0,
                                   "purpose": "x", "created_utc": "2026-12-20T00:00:00+00:00"}))
    create_lock(p["registry_dir"] / ".registry.lock", "test")
    guard_path(p["consent_path"].with_name("consent.json.lock")).write_text("")
    findings = [f for f in run_checks(**p) if f.area == "locks"]
    levels = sorted(f.level for f in findings)
    assert levels == ["info", "problem", "problem"]
    assert running.exists()


def test_bad_ledger_lines_and_malformed_consent_are_problems(tmp_path):
    p = paths(tmp_path)
    p["ledger_path"].write_text('{"type": "claim"}\nnot json\n{"type": "other"}\n')
    p["consent_path"].write_text("{")
    found = problems(run_checks(**p))
    assert {f.area for f in found} == {"ledger", "consent"}
    assert "2 unreadable" in [f for f in found if f.area == "ledger"][0].detail


def test_expired_or_revoked_consent_is_info(tmp_path):
    p = paths(tmp_path)
    ConsentStore(p["consent_path"]).grant("tester", 1, [EligibleSource.VERIFIED_CORRECTION])
    ConsentStore(p["consent_path"]).revoke()
    found = [f for f in run_checks(**p) if f.area == "consent"]
    assert found[0].level == "info" and "off" in found[0].detail


def test_json_output_and_exit_code(tmp_path, capsys):
    paths(tmp_path)["ledger_path"].write_text("nope\n")
    assert cli(args(tmp_path, "--json")) == 1
    data = json.loads(capsys.readouterr().out)
    assert {"area", "level", "detail"} == set(data[0]) and any(d["level"] == "problem" for d in data)
