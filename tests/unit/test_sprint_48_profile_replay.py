"""Sprint 48: replay records for approved base profiles from an explicit local snapshot (no torch)."""

import json
from unittest.mock import Mock

import pytest

from experiments.adapter import evaluate, replay
from nova.evaluation import run_record as rr
from tests.unit.test_sprint_41_independent_evaluation import TOKENS, adapter_dir, oracle, run
from tests.unit.test_sprint_46_base_profiles import FAKE, snapshot

FAKE_TOKENS = list(FAKE["choice_token_ids"])


@pytest.fixture
def profiled(monkeypatch):
    monkeypatch.setitem(rr.APPROVED_BASES, "fake-3b", FAKE)
    monkeypatch.setitem(evaluate.APPROVED_BASES, "fake-3b", FAKE)


def profile_record(adapter=None):
    return evaluate.evaluate("test_ood", oracle, adapter_sha256=adapter, runtime={"device": "gpu"},
                             choice_token_ids=FAKE_TOKENS, profile="fake-3b")


@pytest.fixture
def invoke(tmp_path, heldout_dataset, monkeypatch, capsys):
    loader = Mock(return_value=(oracle, {"device": "fixture"}, FAKE_TOKENS))
    monkeypatch.setattr(evaluate, "torch_scorer", loader)

    def call(record, *extra):
        path = tmp_path / "record.json"
        path.unlink(missing_ok=True)
        evaluate.write_record(record, path)
        code = replay.main([str(path), "--dataset", str(heldout_dataset), *extra])
        return code, json.loads(capsys.readouterr().out)

    return call, loader


def test_profiled_record_replays_from_its_snapshot(profiled, invoke, tmp_path):
    call, loader = invoke
    snap = snapshot(tmp_path)
    code, result = call(profile_record(), "--snapshot", str(snap))
    assert code == 0 and result["status"] == "match" and result["base_profile"] == "fake-3b"
    loader.assert_called_once_with(None, base_dir=snap, files=FAKE["files"])


def test_profiled_record_with_adapter(profiled, invoke, tmp_path):
    call, loader = invoke
    snap, adapter = snapshot(tmp_path), adapter_dir(tmp_path)
    record = profile_record(evaluate.artifact_sha256(adapter))
    code, result = call(record, "--snapshot", str(snap), "--adapter", str(adapter))
    assert code == 0 and result["status"] == "match"


def test_profiled_record_needs_a_snapshot(profiled, invoke):
    call, loader = invoke
    code, result = call(profile_record())
    assert code == 2 and "--snapshot" in result["reason"]
    loader.assert_not_called()


def test_legacy_record_refuses_a_snapshot_and_is_otherwise_unchanged(invoke, tmp_path):
    call, loader = invoke
    loader.return_value = (oracle, {"device": "fixture"}, TOKENS)
    code, result = call(run(), "--snapshot", str(snapshot(tmp_path)))
    assert code == 2 and "omit --snapshot" in result["reason"]
    code, result = call(run())
    assert code == 0 and result["base_profile"] == rr.LEGACY_PROFILE
    loader.assert_called_once_with(None)


@pytest.mark.parametrize("damage", ["tampered", "extra", "missing"])
def test_wrong_snapshot_is_refused_before_scoring(profiled, invoke, tmp_path, damage):
    call, loader = invoke
    snap = snapshot(tmp_path)
    if damage == "tampered":
        (snap / "model.safetensors").write_bytes(b"other")
    elif damage == "extra":
        (snap / "notes.txt").write_text("x")
    else:
        (snap / "tokenizer.json").unlink()
    code, result = call(profile_record(), "--snapshot", str(snap))
    assert code == 2 and "snapshot differs" in result["reason"]
    loader.assert_not_called()


def test_snapshot_changed_during_scoring_is_refused(profiled, invoke, tmp_path):
    call, loader = invoke
    snap = snapshot(tmp_path)

    def tampering(prompts):
        (snap / "model.safetensors").write_bytes(b"changed")
        return oracle(prompts)

    loader.return_value = (tampering, {"device": "fixture"}, FAKE_TOKENS)
    code, result = call(profile_record(), "--snapshot", str(snap))
    assert code == 2 and "snapshot differs" in result["reason"]


def test_withdrawn_or_diverging_profile_is_refused(profiled, invoke, tmp_path, monkeypatch):
    call, loader = invoke
    snap = snapshot(tmp_path)
    record = profile_record()
    monkeypatch.setitem(evaluate.APPROVED_BASES, "fake-3b", {**FAKE, "revision": "d" * 40})
    code, result = call(record, "--snapshot", str(snap))
    assert code == 2 and "disagree" in result["reason"]
    monkeypatch.delitem(rr.APPROVED_BASES, "fake-3b")
    code, result = call(record, "--snapshot", str(snap))
    assert code == 2 and "approved" in result["reason"]
    loader.assert_not_called()


def test_wrong_tokens_and_mismatches_are_reported(profiled, invoke, tmp_path):
    call, loader = invoke
    snap = snapshot(tmp_path)
    loader.return_value = (oracle, {"device": "fixture"}, TOKENS)
    code, result = call(profile_record(), "--snapshot", str(snap))
    assert code == 2 and result["status"] == "refused"
    loader.return_value = (lambda prompts: [[1.0, 0.0, 0.0]] * len(prompts), {"device": "fixture"}, FAKE_TOKENS)
    code, result = call(profile_record(), "--snapshot", str(snap))
    assert code == 1 and result["status"] == "mismatch" and result["mismatches"]
