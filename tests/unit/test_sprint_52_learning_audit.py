"""Sprint 52: read-only `nova learning audit` and append-only consent history tests."""
from __future__ import annotations

import datetime
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from experiments.adapter import evaluate as harness
from nova.cli.learning_cmd import run_learning_command
from nova.cli.main import build_parser
from nova.evaluation import run_record as rr
from nova.learning_audit import SCHEMA, build_learning_audit
from nova.scheduler.learning_gate import ConsentStore, CycleLedger, LearningGateError
from nova.training.adapter_registry import CandidateAdapterRegistry
from nova.training.candidate_collector import EligibleSource
from nova.training.model_registry import ModelRegistry, artifact_sha256
from tests.helpers.evaluation import adapter_dir, reseal, run


def _paths(tmp_path: Path) -> dict[str, Path]:
    return {
        "consent_path": tmp_path / "config" / "learning_consent.json",
        "ledger_path": tmp_path / "models" / "learning" / "ledger.jsonl",
        "candidates_dir": tmp_path / "models" / "candidates",
        "registry_dir": tmp_path / "models" / "registry",
    }


def _cli(tmp_path: Path, *extra: str) -> int:
    p = _paths(tmp_path)
    argv = [
        "learning", "audit",
        "--consent-path", str(p["consent_path"]),
        "--ledger-path", str(p["ledger_path"]),
        "--candidates-dir", str(p["candidates_dir"]),
        "--registry-dir", str(p["registry_dir"]),
        *extra,
    ]
    return run_learning_command(build_parser().parse_args(argv))


def _snapshot(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_empty_workspace_creates_nothing_and_exits_zero(tmp_path, capsys):
    assert _cli(tmp_path, "--json") == 0
    assert list(tmp_path.iterdir()) == []
    report = json.loads(capsys.readouterr().out)
    assert report["schema"] == SCHEMA
    assert report["consent"]["enabled"] is False
    assert report["consent"]["history"] == []
    assert report["activity"]["remaining_cycles_24h"] == 0
    assert report["issues"] == []


def test_consent_history_tracks_grant_revoke_regrant_and_validates_fields(tmp_path):
    p = _paths(tmp_path)
    store = ConsentStore(p["consent_path"])
    t0 = datetime.datetime(2026, 12, 21, 6, 0, tzinfo=datetime.timezone.utc)
    c1 = store.grant("SECRET_OPERATOR", 1, [EligibleSource.VERIFIED_CORRECTION], max_cycles_per_day=2, now=t0)
    store.revoke(now=t0 + datetime.timedelta(minutes=10))
    c2 = store.grant("SECRET_OPERATOR", 2, [EligibleSource.VERIFIED_CORRECTION], allow_synthetic=True, now=t0 + datetime.timedelta(minutes=20))

    audit = build_learning_audit(**p, now=t0 + datetime.timedelta(minutes=25))
    assert not audit["issues"]
    assert audit["consent"]["enabled"] is True
    assert [e["event"] for e in audit["consent"]["history"]] == ["granted", "revoked", "granted"]
    assert audit["consent"]["history"][0]["consent_id"] == c1.consent_id
    assert audit["consent"]["history"][2]["consent_id"] == c2.consent_id
    assert "SECRET_OPERATOR" not in json.dumps(audit)

    # Inject bad optional fields into history
    store.history_path.write_text(
        store.history_path.read_text(encoding="utf-8")
        + json.dumps({
            "event": "granted", "at_utc": t0.isoformat(), "consent_id": "abc", "version": 4,
            "allowed_sources": ["BAD_SOURCE"], "granted_by": "LEAK",
        }) + "\n",
        encoding="utf-8",
    )
    bad = build_learning_audit(**p, now=t0 + datetime.timedelta(minutes=25))
    assert any(i["area"] == "consent_history" for i in bad["issues"])
    assert "LEAK" not in json.dumps(bad)

    # Refuse symlinked/directory history target before mutating consent
    dir_p = _paths(tmp_path / "hist_dir")
    dir_p["consent_path"].parent.mkdir(parents=True)
    hist_dir = dir_p["consent_path"].with_name(dir_p["consent_path"].name + ".history.jsonl")
    hist_dir.mkdir()
    with pytest.raises(LearningGateError, match="not a regular file"):
        ConsentStore(dir_p["consent_path"]).grant("op", 1, [EligibleSource.VERIFIED_CORRECTION], now=t0)
    assert not dir_p["consent_path"].exists()


def test_populated_workspace_correlates_attempts_lineage_evidence_and_daily_cap(tmp_path, heldout_dataset, capsys):
    p = _paths(tmp_path)
    t0 = datetime.datetime(2026, 12, 21, 6, 0, tzinfo=datetime.timezone.utc)
    store = ConsentStore(p["consent_path"])
    consent = store.grant("operator", 1, [EligibleSource.VERIFIED_CORRECTION], max_cycles_per_day=3, now=t0)
    ledger = CycleLedger(p["ledger_path"])
    attempt_id = ledger.claim(consent, now=t0 + datetime.timedelta(minutes=5))
    # Future-dated claim counts against 24h cap (matching CycleLedger.claim)
    ledger.claim(consent, now=t0 + datetime.timedelta(hours=2))
    ledger.record_training_start(consent, attempt_id, "cand_1", [
        {"prompt": "p1", "completion": "c1", "source_type": "VERIFIED_CORRECTION", "lineage_hash": "lin_1"},
    ])
    ledger.record_outcome(
        cycle_id="cyc_1", attempt_id=attempt_id, consent_id=consent.consent_id,
        consent_version=consent.version, state="COMPLETED", samples_curated=2, samples_passed_gate=1,
        dropped_samples={"heldout": 1}, candidate_id="cand_1", registered=True,
        reasons=["BUSY: lock held SECRET_PATH"], lineage_hashes=["lin_1"],
    )
    ledger.record_outcome(
        cycle_id="cyc_unlinked", attempt_id=None, consent_id=None, consent_version=None,
        state="DISABLED", samples_curated=0, samples_passed_gate=0,
        dropped_samples={}, candidate_id=None, registered=False,
        reasons=["DISABLED: consent expired"], lineage_hashes=[],
    )

    champion_dir = tmp_path / "models" / "champion"
    source_adapter = adapter_dir(tmp_path, name="src_adapter", payload=b"real-bytes")
    cand_reg = CandidateAdapterRegistry(p["candidates_dir"], champion_dir)
    cand_reg.register_candidate("cand_1", source_adapter, "Qwen/Qwen2.5-3B-Instruct")
    digest = artifact_sha256(source_adapter)

    reg = ModelRegistry(p["registry_dir"], champion_dir)
    reg.register_initial_champion("base", "Qwen/Qwen2.5-3B-Instruct", overall_score=0.5)
    rec = run(adapter=digest)
    rec_path = tmp_path / "rec.json"
    harness.write_record(rec, rec_path)
    reg.import_evaluation(rec_path, heldout_dataset, "cand_1")

    before = _snapshot(tmp_path)
    audit = build_learning_audit(**p, dataset_dir=heldout_dataset, now=t0 + datetime.timedelta(hours=1))
    assert not audit["issues"]
    assert audit["activity"]["claims_last_24h_current_consent"] == 2
    assert audit["activity"]["future_dated_claims"] == 1
    assert audit["activity"]["max_cycles_per_day"] == 3
    assert audit["activity"]["remaining_cycles_24h"] == 1
    assert audit["consent"]["ledger_consents"] == [{"consent_id": consent.consent_id, "version": consent.version}]
    assert len(audit["attempts"]) == 2
    assert len(audit["unlinked_outcomes"]) == 1
    assert audit["attempts"][0]["reason_codes"] == ["BUSY"]
    assert "SECRET_PATH" not in json.dumps(audit)
    assert audit["candidates"][0]["adapter_sha256"] == digest
    assert audit["candidates"][0]["adapter_status"] == "ok"
    assert audit["candidates"][0]["lineage"]["lineage_hashes"] == ["lin_1"]
    assert audit["evaluation_evidence"][0]["scores_reverified"] is True
    assert audit["evaluation_evidence"][0]["linked_candidates"] == ["cand_1"]
    assert audit["registry_summary"]["active_version"] == "v1"
    assert _snapshot(tmp_path) == before

    # Revoked consent forces remaining_cycles_24h == 0
    store.revoke(now=t0 + datetime.timedelta(hours=1, minutes=5))
    revoked_audit = build_learning_audit(**p, now=t0 + datetime.timedelta(hours=1, minutes=10))
    assert revoked_audit["consent"]["enabled"] is False
    assert revoked_audit["activity"]["remaining_cycles_24h"] == 0

    assert _cli(tmp_path, "--dataset-dir", str(heldout_dataset)) == 0
    text = capsys.readouterr().out
    assert "=== NOVA Learning Audit (Read-Only) ===" in text
    assert "cand_1 [REGISTERED]" in text
    assert "Issues: none" in text


def test_corrupt_files_malformed_record_traversal_and_symlinks_without_echo(tmp_path, capsys):
    p = _paths(tmp_path)
    p["consent_path"].parent.mkdir(parents=True)
    p["ledger_path"].parent.mkdir(parents=True)
    p["candidates_dir"].mkdir(parents=True)
    p["registry_dir"].mkdir(parents=True)
    evals = p["registry_dir"] / "evaluations"
    evals.mkdir()

    secret = "DO_NOT_LEAK_PAYLOAD"
    p["consent_path"].write_text("{", encoding="utf-8")
    p["consent_path"].with_name(p["consent_path"].name + ".history.jsonl").write_text(f"bad {secret}\n", encoding="utf-8")
    p["ledger_path"].write_text("\n".join(f"bad {secret}" for _ in range(6)) + "\n", encoding="utf-8")
    (p["candidates_dir"] / "candidate_registry.json").write_text("{corrupt", encoding="utf-8")
    (p["registry_dir"] / "registry_manifest.json").write_text("{corrupt", encoding="utf-8")

    # Self-digested malformed record with dataset_dir=None must NOT crash
    bad_rec = reseal({**run(), "scores": {"property_switch": "broken"}})
    (evals / f"{bad_rec['run_id']}.json").write_bytes(rr.canonical(bad_rec))
    (evals / ".half.staging").write_text("x", encoding="utf-8")

    assert _cli(tmp_path) == 1
    out = capsys.readouterr().out
    assert "[PROBLEM] consent:" in out
    assert "[PROBLEM] consent_history:" in out
    assert "[PROBLEM] ledger: 6 unreadable or invalid ledger line(s): 1, 2, 3, 4, 5 ..." in out
    assert "[PROBLEM] candidates:" in out
    assert "[PROBLEM] registry:" in out
    assert "[PROBLEM] evaluations:" in out
    assert secret not in out

    # Candidate adapter_dir traversal outside root and == root flagged
    trav_p = _paths(tmp_path / "trav")
    trav_p["candidates_dir"].mkdir(parents=True)
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    (trav_p["candidates_dir"] / "candidate_registry.json").write_text(json.dumps({
        "candidates": {
            "c_out": {"candidate_id": "c_out", "base_model_name_or_path": "b", "adapter_dir": str(outside_dir)},
            "c_root": {"candidate_id": "c_root", "base_model_name_or_path": "b", "adapter_dir": str(trav_p["candidates_dir"])},
            "c_wrong": {"candidate_id": "c_other", "base_model_name_or_path": "b", "adapter_dir": str(outside_dir)},
        },
    }), encoding="utf-8")
    trav_report = build_learning_audit(**trav_p)
    assert sum(1 for i in trav_report["issues"] if i["area"] == "candidates") == 3

    # Naive now rejected
    with pytest.raises(ValueError, match="time zone"):
        build_learning_audit(**_paths(tmp_path / "naive"), now=datetime.datetime(2026, 12, 21, 6, 0))

    # Parent symlink check via mock
    clean_p = _paths(tmp_path / "clean")
    real_is_symlink = Path.is_symlink

    def fake_symlink(self: Path) -> bool:
        return True if self in (clean_p["candidates_dir"].parent, clean_p["registry_dir"].parent) else real_is_symlink(self)

    with patch.object(Path, "is_symlink", fake_symlink):
        sym_report = build_learning_audit(**clean_p)
    assert any(i["area"] == "candidates" and "symlink" in i["detail"] for i in sym_report["issues"])
    assert any(i["area"] == "registry" and "symlink" in i["detail"] for i in sym_report["issues"])


def test_adapter_symlinks_unc_duplicate_claims_and_reason_allowlist(tmp_path):
    from nova.learning_audit import _extract_reason_codes, _safe_adapter_digest
    from nova.training.model_registry import ArtifactIntegrityError

    assert _extract_reason_codes(["BUSY: lock", "SECRET_TOKEN leaked"]) == ["BUSY", "OTHER"]

    # UNC & traversal & relative symlink inside candidates_dir
    cand_root = tmp_path / "cands"
    cand_root.mkdir()
    real_cand = cand_root / "real_cand"
    real_cand.mkdir()
    (real_cand / "adapter_model.safetensors").write_bytes(b"ok")
    assert _safe_adapter_digest(cand_root, "//server/share/x") == (None, "outside_root")
    assert _safe_adapter_digest(cand_root, "../escape") == (None, "outside_root")

    real_is_symlink = Path.is_symlink

    def fake_rel_link(self: Path) -> bool:
        return True if self == cand_root.resolve() / "link_cand" else real_is_symlink(self)

    with patch.object(Path, "is_symlink", fake_rel_link):
        assert _safe_adapter_digest(cand_root, "link_cand") == (None, "symlink")

    # Interior symlink ArtifactIntegrityError maps to "symlink" (M-2)
    with patch("nova.training.model_registry.artifact_sha256", side_effect=ArtifactIntegrityError("Adapter artifact contains a symlink: x")):
        assert _safe_adapter_digest(cand_root, str(real_cand)) == (None, "symlink")

    # Duplicate attempt_id claims & cross-offset aware sorting
    p = _paths(tmp_path / "dup")
    p["ledger_path"].parent.mkdir(parents=True)
    lines = [
        json.dumps({"type": "claim", "attempt_id": "a1", "consent_id": "c1", "consent_version": 1,
                    "at_utc": "2026-12-21T08:00:00+00:00"}),
        json.dumps({"type": "claim", "attempt_id": "a1", "consent_id": "c1", "consent_version": 1,
                    "at_utc": "2026-12-21T08:05:00+00:00"}),
        json.dumps({"type": "claim", "attempt_id": "a2", "consent_id": "c1", "consent_version": 1,
                    "at_utc": "2026-12-21T05:00:00-02:00"}),  # 07:00 UTC -> sorts before a1!
    ]
    p["ledger_path"].write_text("\n".join(lines) + "\n", encoding="utf-8")
    now = datetime.datetime(2026, 12, 21, 9, 0, tzinfo=datetime.timezone.utc)
    rep = build_learning_audit(**p, now=now)
    assert any(i["area"] == "ledger" and "duplicate claim" in i["detail"] for i in rep["issues"])
    assert [a["attempt_id"] for a in rep["attempts"]] == ["a2", "a1"]
