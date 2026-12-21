"""Sprint 50: read-only `nova doctor check` tests (zero cross-test-module imports)."""
from __future__ import annotations

import datetime
import json
import socket
from pathlib import Path
from unittest.mock import patch

import pytest

from experiments.adapter import evaluate as harness
from nova.cli.doctor_cmd import run_doctor_command
from nova.cli.main import build_parser
from nova.doctor_check import run_checks
from nova.evaluation import run_record as rr
from nova.locking import create_lock, guard_path
from nova.scheduler.learning_gate import ConsentStore, CycleLedger
from nova.training.candidate_collector import EligibleSource
from nova.training.model_registry import ModelRegistry, ModelRegistryManifest
from tests.helpers.evaluation import FAKE, oracle, run


def _paths(tmp_path: Path) -> dict[str, Path]:
    return {
        "registry_dir": tmp_path / "registry",
        "champion_dir": tmp_path / "champion",
        "consent_path": tmp_path / "consent.json",
        "ledger_path": tmp_path / "ledger.jsonl",
    }


def _args(tmp_path: Path, *extra: str) -> list[str]:
    p = _paths(tmp_path)
    return [
        "doctor", "check",
        "--registry-dir", str(p["registry_dir"]),
        "--champion-dir", str(p["champion_dir"]),
        "--consent-path", str(p["consent_path"]),
        "--ledger-path", str(p["ledger_path"]),
        *extra,
    ]


def _cli(argv: list[str]) -> int:
    return run_doctor_command(build_parser().parse_args(argv))


def _snapshot_tree(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _healthy(tmp_path: Path, dataset: Path, *, granted_by: str = "tester"):
    p = _paths(tmp_path)
    reg = ModelRegistry(p["registry_dir"], p["champion_dir"])
    reg.register_initial_champion("base", "base", overall_score=0.5)
    record = run()
    rec_path = tmp_path / "rec.json"
    harness.write_record(record, rec_path)
    reg.import_evaluation(rec_path, dataset, "base")
    ConsentStore(p["consent_path"]).grant(granted_by, 1, [EligibleSource.VERIFIED_CORRECTION])
    ledger = CycleLedger(p["ledger_path"])
    consent, _ = ConsentStore(p["consent_path"]).check()
    ledger.claim(consent)
    return reg, record


def _problems(findings):
    return [f for f in findings if f.level == "problem"]


def test_empty_workspace_is_info_only_and_creates_nothing(tmp_path, capsys):
    assert _cli(_args(tmp_path)) == 0
    assert list(tmp_path.iterdir()) == []
    out = capsys.readouterr().out
    assert "[OK] locks" in out and "[INFO] registry" in out
    assert "[INFO] ledger" in out and "[INFO] consent" in out


def test_healthy_state_passes_changes_nothing_and_does_not_echo_granted_by(tmp_path, heldout_dataset, capsys):
    secret_name = "PRIVATE_OPERATOR_TOKEN"
    _healthy(tmp_path, heldout_dataset, granted_by=secret_name)
    before = _snapshot_tree(tmp_path)
    assert _cli(_args(tmp_path, "--dataset-dir", str(heldout_dataset))) == 0
    out = capsys.readouterr().out
    assert "[OK] registry" in out and "scores re-verified" in out and "learning is on" in out
    assert secret_name not in out
    assert _snapshot_tree(tmp_path) == before


def test_empty_registry_manifest_without_pointer_is_info(tmp_path):
    p = _paths(tmp_path)
    p["registry_dir"].mkdir()
    (p["registry_dir"] / "registry_manifest.json").write_text(
        ModelRegistryManifest().model_dump_json(), encoding="utf-8",
    )
    findings = run_checks(**p)
    assert not _problems(findings)
    reg_finding = [f for f in findings if f.area == "registry"][0]
    assert reg_finding.level == "info" and "no active champion" in reg_finding.detail


def test_orphan_pointer_with_missing_or_empty_manifest_is_a_problem(tmp_path):
    p = _paths(tmp_path)
    p["champion_dir"].mkdir()
    (p["champion_dir"] / "active_champion.json").write_text(
        json.dumps({"active_version": "v1", "model_id": "base", "adapter_path": None}),
        encoding="utf-8",
    )
    found = _problems(run_checks(**p))
    assert len(found) == 1 and found[0].area == "registry" and "orphan" in found[0].detail
    assert not p["registry_dir"].exists()

    p["registry_dir"].mkdir()
    (p["registry_dir"] / "registry_manifest.json").write_text(
        ModelRegistryManifest().model_dump_json(), encoding="utf-8",
    )
    found = _problems(run_checks(**p))
    assert len(found) == 1 and found[0].area == "registry" and "orphan" in found[0].detail


def test_interrupted_activation_mismatch_missing_dir_status_and_corrupt_manifest(tmp_path, heldout_dataset):
    reg, _ = _healthy(tmp_path, heldout_dataset)
    p = _paths(tmp_path)

    # Field mismatch in pointer
    orig_pointer = reg.pointer_file.read_text(encoding="utf-8")
    bad_pointer = json.loads(orig_pointer)
    bad_pointer["model_id"] = "other"
    reg.pointer_file.write_text(json.dumps(bad_pointer), encoding="utf-8")
    assert any("does not match" in f.detail for f in _problems(run_checks(**p)))

    # Missing champion directory
    reg.pointer_file.unlink()
    reg.champion_dir.rmdir()
    assert any("champion folder" in f.detail for f in _problems(run_checks(**p)))

    # Non-ACTIVE status on active version
    orig_manifest = reg.manifest_file.read_text(encoding="utf-8")
    reg.champion_dir.mkdir()
    reg.pointer_file.write_text(orig_pointer, encoding="utf-8")
    bad_status = json.loads(orig_manifest)
    bad_status["versions"]["v1"]["status"] = "PREVIOUS"
    reg.manifest_file.write_text(json.dumps(bad_status), encoding="utf-8")
    assert any("inconsistent active champion metadata" in f.detail for f in _problems(run_checks(**p)))

    # Unregistered active champion (must not echo raw string)
    evil = "ANSI_OR_UNREGISTERED_ID"
    unreg = json.loads(orig_manifest)
    unreg["active_champion_version"] = evil
    reg.manifest_file.write_text(json.dumps(unreg), encoding="utf-8")
    probs = _problems(run_checks(**p))
    assert any("unregistered active champion" in f.detail for f in probs)
    assert all(evil not in f.detail for f in probs)

    # Interrupted activation
    pending = json.loads(orig_manifest)
    pending["pending_activation"] = {"kind": "promotion", "from": "v1", "to": "v2", "to_status": "CANARY"}
    reg.manifest_file.write_text(json.dumps(pending), encoding="utf-8")
    assert any("interrupted activation" in f.detail for f in _problems(run_checks(**p)))

    # Corrupt manifest
    reg.manifest_file.write_text("{corrupt", encoding="utf-8")
    assert any("malformed" in f.detail for f in _problems(run_checks(**p)))


def test_tampered_record_spoofed_run_id_staging_and_missing_dataset(tmp_path, heldout_dataset):
    reg, record = _healthy(tmp_path, heldout_dataset)
    p = _paths(tmp_path)
    stored = reg.records_dir / f"{record['run_id']}.json"
    body = json.loads(stored.read_text(encoding="utf-8"))
    body["runtime"]["device"] = "cpu"
    stored.write_text(json.dumps(body), encoding="utf-8")
    (reg.records_dir / ".x.json.staging").write_text("partial", encoding="utf-8")
    (reg.records_dir / "notes.txt").write_text("stray", encoding="utf-8")

    # Spoofed run_id that matches filename and self-digest, but isn't 24-hex prefix
    spoof = json.loads(json.dumps(record))
    spoof["run_id"] = "foo"
    spoof["record_sha256"] = rr.record_digest(spoof)
    (reg.records_dir / "foo.json").write_bytes(rr.canonical(spoof))

    found = _problems(run_checks(**p))
    assert {f.area for f in found} == {"records"} and len(found) == 4

    # Missing --dataset-dir must report problem even if no records exist
    empty_p = _paths(tmp_path / "empty")
    found = _problems(run_checks(**empty_p, dataset_dir=tmp_path / "no-such-dataset"))
    assert len(found) == 1 and found[0].area == "records" and "missing" in found[0].detail


def test_unreadable_records_dir_is_problem(tmp_path, heldout_dataset):
    reg, _ = _healthy(tmp_path, heldout_dataset)
    with patch.object(Path, "iterdir", side_effect=PermissionError("denied")):
        found = _problems(run_checks(**_paths(tmp_path)))
    assert len(found) == 1 and found[0].area == "records" and "can't be read" in found[0].detail
    assert reg.records_dir.exists()


def test_withdrawn_profile_is_a_problem(tmp_path, heldout_dataset, monkeypatch):
    monkeypatch.setitem(rr.APPROVED_BASES, "fake-3b", FAKE)
    monkeypatch.setitem(harness.APPROVED_BASES, "fake-3b", FAKE)
    reg, _ = _healthy(tmp_path, heldout_dataset)
    record = harness.evaluate(
        "test_iid", oracle, adapter_sha256=None, runtime={"device": "cpu"},
        choice_token_ids=FAKE["choice_token_ids"], profile="fake-3b",
    )
    path = tmp_path / "rec3b.json"
    harness.write_record(record, path)
    reg.import_evaluation(path, heldout_dataset, "cand")
    assert not _problems(run_checks(**_paths(tmp_path)))
    monkeypatch.delitem(rr.APPROVED_BASES, "fake-3b")
    found = _problems(run_checks(**_paths(tmp_path)))
    assert len(found) == 1 and "approved" in found[0].detail


def test_stale_lock_guard_and_running_marker_are_problems_live_lock_is_info(tmp_path, heldout_dataset):
    _healthy(tmp_path, heldout_dataset)
    p = _paths(tmp_path)
    running = p["ledger_path"].with_name("ledger.jsonl.running")
    running.write_text(json.dumps({
        "pid": 999999, "host": socket.gethostname(), "process_started": 1.0,
        "purpose": "x", "created_utc": "2026-12-20T00:00:00+00:00",
    }), encoding="utf-8")
    create_lock(p["registry_dir"] / ".registry.lock", "test")
    guard_path(p["consent_path"].with_name("consent.json.lock")).write_text("", encoding="utf-8")
    findings = [f for f in run_checks(**p) if f.area == "locks"]
    assert sorted(f.level for f in findings) == ["info", "problem", "problem"]
    assert running.exists()


def test_symlink_checks_block_traversal(tmp_path):
    p = _paths(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / ".registry.lock").write_text("SECRET_LOCK_CONTENT", encoding="utf-8")
    reg_link = p["registry_dir"]
    try:
        reg_link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    found = _problems(run_checks(**p))
    assert any(f.area == "locks" and "parent directory" in f.detail and "symlink" in f.detail for f in found)
    assert all("SECRET_LOCK_CONTENT" not in f.detail for f in found)
    assert any(f.area == "registry" and "symlink" in f.detail for f in found)
    assert any(f.area == "records" and "symlink" in f.detail for f in found)


def test_lock_parent_symlink_blocked_via_mock(tmp_path):
    p = _paths(tmp_path)
    real_is_symlink = Path.is_symlink

    def fake_is_symlink(self: Path) -> bool:
        if self == p["registry_dir"]:
            return True
        return real_is_symlink(self)

    with patch.object(Path, "is_symlink", fake_is_symlink):
        found = _problems(run_checks(**p))
    assert any(f.area == "locks" and "parent directory" in f.detail for f in found)
    assert any(f.area == "registry" and "symlink" in f.detail for f in found)
    assert any(f.area == "records" and "symlink" in f.detail for f in found)


def test_bad_ledger_lines_outcome_truncation_and_malformed_consent(tmp_path):
    p = _paths(tmp_path)
    secret_marker = "DO_NOT_ECHO_THIS_SECRET"
    valid_outcome = {
        "type": "outcome", "at_utc": "2026-12-20T00:00:00+00:00",
        "cycle_id": "c1", "state": "COMPLETED", "attempt_id": "a1", "consent_id": "id1",
        "consent_version": 1, "samples_curated": 4, "samples_passed_gate": 3,
        "dropped_samples": {"heldout": 1}, "candidate_id": "cand1", "registered": True,
        "reasons": [], "lineage_hashes": ["h1"],
    }
    lines = [
        json.dumps({"type": "claim", "attempt_id": "a1", "consent_id": "c1", "consent_version": 1,
                    "at_utc": "2026-12-20T00:00:00+00:00"}),
        json.dumps(valid_outcome),
        "not json " + secret_marker,
        json.dumps({"type": "other", "at_utc": "2026-12-20T00:00:00+00:00"}),
        json.dumps({"type": "claim", "consent_id": "c1"}),
        json.dumps({"type": "claim", "attempt_id": "a2", "consent_id": "c1", "consent_version": True,
                    "at_utc": "2026-12-20T00:00:00+00:00"}),
        json.dumps({"type": "training_start", "attempt_id": "a1", "consent_id": "c1", "candidate_id": "x",
                    "lineage_hashes": [], "row_digests": [], "at_utc": "2026-12-20T00:00:00+00:00"}),
        json.dumps({"type": "outcome", "at_utc": "2026-12-20T00:00:00+00:00"}),
        '{"type": "claim", "type": "claim", "at_utc": "2026-12-20T00:00:00+00:00"}',
        json.dumps({"type": "claim", "attempt_id": "a3", "consent_id": "c1", "consent_version": 1,
                    "at_utc": "2026-12-20T00:00:00"}),  # naive timestamp
        json.dumps({**valid_outcome, "samples_curated": -1}),
        json.dumps({**valid_outcome, "dropped_samples": {"heldout": "bad"}}),
    ]
    p["ledger_path"].write_text("\n".join(lines) + "\n", encoding="utf-8")
    p["consent_path"].write_text("{", encoding="utf-8")
    found = _problems(run_checks(**p))
    assert {f.area for f in found} == {"ledger", "consent"}
    ledger_detail = [f.detail for f in found if f.area == "ledger"][0]
    assert ledger_detail == "10 unreadable or invalid ledger line(s): 3, 4, 5, 6, 7 ..."
    assert secret_marker not in ledger_detail

    # Directory at consent path
    dir_p = _paths(tmp_path / "dir_consent")
    dir_p["consent_path"].mkdir(parents=True)
    found = _problems(run_checks(**dir_p))
    assert len(found) == 1 and found[0].area == "consent" and "not a regular file" in found[0].detail


def test_expired_and_revoked_consent_are_info_and_overlong_is_problem(tmp_path):
    p = _paths(tmp_path)
    consent = ConsentStore(p["consent_path"]).grant("tester", 1, [EligibleSource.VERIFIED_CORRECTION])
    future = consent.expires_at_utc + datetime.timedelta(seconds=5)
    found = [f for f in run_checks(**p, now=future) if f.area == "consent"]
    assert found[0].level == "info" and "expired" in found[0].detail

    overlong = consent.model_copy(update={
        "expires_at_utc": consent.granted_at_utc + datetime.timedelta(days=10),
    })
    p["consent_path"].write_text(overlong.model_dump_json(), encoding="utf-8")
    found = [f for f in run_checks(**p) if f.area == "consent"]
    assert found[0].level == "problem" and "7-day maximum" in found[0].detail

    ConsentStore(p["consent_path"]).grant("tester", 1, [EligibleSource.VERIFIED_CORRECTION])
    ConsentStore(p["consent_path"]).revoke()
    found = [f for f in run_checks(**p) if f.area == "consent"]
    assert found[0].level == "info" and "off" in found[0].detail


def test_json_output_and_exit_code(tmp_path, capsys):
    assert _cli(_args(tmp_path, "--json")) == 0
    ok_data = json.loads(capsys.readouterr().out)
    assert all(d["level"] != "problem" for d in ok_data)

    _paths(tmp_path)["ledger_path"].write_text("nope\n", encoding="utf-8")
    assert _cli(_args(tmp_path, "--json")) == 1
    data = json.loads(capsys.readouterr().out)
    assert {"area", "level", "detail"} == set(data[0]) and any(d["level"] == "problem" for d in data)
