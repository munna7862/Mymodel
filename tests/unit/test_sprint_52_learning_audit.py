"""Sprint 52: read-only `nova learning audit` and append-only consent history tests."""
from __future__ import annotations

import datetime
import json
from pathlib import Path
from unittest.mock import patch

from experiments.adapter import evaluate as harness
from nova.cli.learning_cmd import run_learning_command
from nova.cli.main import build_parser
from nova.learning_audit import SCHEMA, build_learning_audit
from nova.scheduler.learning_gate import ConsentStore, CycleLedger
from nova.training.adapter_registry import CandidateAdapterRegistry
from nova.training.candidate_collector import EligibleSource
from nova.training.model_registry import ModelRegistry, artifact_sha256
from tests.helpers.evaluation import adapter_dir, run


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
    assert report["issues"] == []
    assert report["candidates"] == []
    assert report["evaluation_evidence"] == []


def test_consent_history_tracks_grant_revoke_regrant_without_granted_by(tmp_path):
    p = _paths(tmp_path)
    store = ConsentStore(p["consent_path"])
    t0 = datetime.datetime(2026, 12, 21, 6, 0, tzinfo=datetime.timezone.utc)
    store.grant("SECRET_OPERATOR", 1, [EligibleSource.VERIFIED_CORRECTION], max_cycles_per_day=2, now=t0)
    store.revoke(now=t0 + datetime.timedelta(minutes=10))
    store.grant("SECRET_OPERATOR", 2, [EligibleSource.VERIFIED_CORRECTION], allow_synthetic=True, now=t0 + datetime.timedelta(minutes=20))

    audit = build_learning_audit(**p, now=t0 + datetime.timedelta(minutes=25))
    assert not audit["issues"]
    assert audit["consent"]["enabled"] is True
    assert [e["event"] for e in audit["consent"]["history"]] == ["granted", "revoked", "granted"]
    assert "SECRET_OPERATOR" not in json.dumps(audit)


def test_populated_workspace_correlates_attempts_lineage_evidence_and_daily_cap(tmp_path, heldout_dataset, capsys):
    p = _paths(tmp_path)
    t0 = datetime.datetime(2026, 12, 21, 6, 0, tzinfo=datetime.timezone.utc)
    store = ConsentStore(p["consent_path"])
    consent = store.grant("operator", 1, [EligibleSource.VERIFIED_CORRECTION], max_cycles_per_day=3, now=t0)
    ledger = CycleLedger(p["ledger_path"])
    attempt_id = ledger.claim(consent, now=t0 + datetime.timedelta(minutes=5))
    ledger.record_training_start(consent, attempt_id, "cand_1", [
        {"prompt": "p1", "completion": "c1", "source_type": "VERIFIED_CORRECTION", "lineage_hash": "lin_1"},
    ])
    ledger.record_outcome(
        cycle_id="cyc_1", attempt_id=attempt_id, consent_id=consent.consent_id,
        consent_version=consent.version, state="COMPLETED", samples_curated=2, samples_passed_gate=1,
        dropped_samples={"heldout": 1}, candidate_id="cand_1", registered=True, reasons=[], lineage_hashes=["lin_1"],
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
    assert audit["activity"]["claims_last_24h_current_consent"] == 1
    assert audit["activity"]["max_cycles_per_day"] == 3
    assert audit["activity"]["remaining_cycles_24h"] == 2
    assert len(audit["attempts"]) == 1
    assert audit["attempts"][0]["outcome_state"] == "COMPLETED"
    assert audit["attempts"][0]["candidate_id"] == "cand_1"
    assert audit["candidates"][0]["adapter_sha256"] == digest
    assert audit["candidates"][0]["lineage"]["lineage_hashes"] == ["lin_1"]
    assert audit["evaluation_evidence"][0]["scores_reverified"] is True
    assert audit["evaluation_evidence"][0]["linked_candidates"] == ["cand_1"]
    assert audit["registry_summary"]["active_version"] == "v1"
    assert _snapshot(tmp_path) == before

    assert _cli(tmp_path, "--dataset-dir", str(heldout_dataset)) == 0
    text = capsys.readouterr().out
    assert "=== NOVA Learning Audit (Read-Only) ===" in text
    assert "Candidates: 1 registered" in text
    assert "Issues: none" in text


def test_corrupt_files_and_symlinks_reported_without_echo(tmp_path, capsys):
    p = _paths(tmp_path)
    p["consent_path"].parent.mkdir(parents=True)
    p["ledger_path"].parent.mkdir(parents=True)
    p["candidates_dir"].mkdir(parents=True)
    secret = "DO_NOT_LEAK_PAYLOAD"
    p["consent_path"].write_text("{", encoding="utf-8")
    p["consent_path"].with_name(p["consent_path"].name + ".history.jsonl").write_text(f"bad {secret}\n", encoding="utf-8")
    p["ledger_path"].write_text(f"bad {secret}\n", encoding="utf-8")
    (p["candidates_dir"] / "candidate_registry.json").write_text("{corrupt", encoding="utf-8")

    assert _cli(tmp_path, "--json") == 1
    report = json.loads(capsys.readouterr().out)
    areas = {i["area"] for i in report["issues"]}
    assert {"consent", "consent_history", "ledger", "candidates"}.issubset(areas)
    assert secret not in json.dumps(report)

    # Parent symlink check via mock (portable across Windows without symlink privileges)
    clean_p = _paths(tmp_path / "clean")
    real_is_symlink = Path.is_symlink

    def fake_symlink(self: Path) -> bool:
        return True if self == clean_p["candidates_dir"] else real_is_symlink(self)

    with patch.object(Path, "is_symlink", fake_symlink):
        sym_report = build_learning_audit(**clean_p)
    assert any(i["area"] == "candidates" and "symlink" in i["detail"] for i in sym_report["issues"])
