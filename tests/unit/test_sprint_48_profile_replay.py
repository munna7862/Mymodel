"""Sprint 48: replay records for approved base profiles and guarded NF4 records."""
from __future__ import annotations

import json
from unittest.mock import Mock

import pytest

from experiments.adapter import evaluate, nf4, replay
from nova.evaluation import run_record as rr
from tests.helpers.evaluation import (
    FAKE,
    TOKENS,
    adapter_dir,
    oracle,
    run,
    snapshot,
)

FAKE_TOKENS = list(FAKE["choice_token_ids"])
QWEN_PROFILE = "qwen2.5-3b"
QWEN_TOKENS = list(evaluate.APPROVED_BASES[QWEN_PROFILE]["choice_token_ids"])
NF4_RUNTIME = {
    "device": "cuda:0 NVIDIA GeForce RTX 3050 6GB Laptop GPU",
    "torch": "2.7.1+cu126",
    "cuda": "12.6",
    "bitsandbytes": "0.48.2",
    "batch_size": 1,
    "max_tokens": 512,
    "quantization": "nf4_double_fp16",
    "nf4_source_sha256": "a" * 64,
}


@pytest.fixture
def profiled(monkeypatch):
    monkeypatch.setitem(rr.APPROVED_BASES, "fake-3b", FAKE)
    monkeypatch.setitem(evaluate.APPROVED_BASES, "fake-3b", FAKE)


def profile_record(adapter=None):
    return evaluate.evaluate(
        "test_ood", oracle, adapter_sha256=adapter, runtime={"device": "gpu"},
        choice_token_ids=FAKE_TOKENS, profile="fake-3b",
    )


def nf4_record(adapter=None):
    return evaluate.evaluate(
        "test_ood", oracle, adapter_sha256=adapter, runtime=NF4_RUNTIME,
        choice_token_ids=QWEN_TOKENS, profile=QWEN_PROFILE,
    )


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
    assert code == 0 and result["status"] == "match"
    assert result["base_profile"] == "fake-3b" and result["quantization"] is None
    loader.assert_called_once_with(None, base_dir=snap, files=FAKE["files"])


def test_profiled_record_with_adapter(profiled, invoke, tmp_path):
    call, _ = invoke
    snap, adapter = snapshot(tmp_path), adapter_dir(tmp_path)
    record = profile_record(evaluate.artifact_sha256(adapter))
    code, result = call(record, "--snapshot", str(snap), "--adapter", str(adapter))
    assert code == 0 and result["status"] == "match"


def test_profiled_record_needs_a_snapshot(profiled, invoke):
    call, loader = invoke
    code, result = call(profile_record())
    assert code == 2 and "--snapshot" in result["reason"]
    loader.assert_not_called()


def test_legacy_record_refuses_snapshot_and_nf4_and_is_unchanged(invoke, tmp_path):
    call, loader = invoke
    loader.return_value = (oracle, {"device": "fixture"}, TOKENS)
    code, result = call(run(), "--snapshot", str(snapshot(tmp_path)))
    assert code == 2 and "omit --snapshot" in result["reason"]
    code, result = call(run(), "--nf4")
    assert code == 2 and "--nf4" in result["reason"]
    code, result = call(run())
    assert code == 0 and result["base_profile"] == rr.LEGACY_PROFILE and result["quantization"] is None
    loader.assert_called_once_with(None)


@pytest.mark.parametrize("damage", ["tampered", "extra", "missing"])
def test_wrong_snapshot_is_refused_before_scoring(profiled, invoke, tmp_path, damage):
    call, loader = invoke
    snap = snapshot(tmp_path)
    if damage == "tampered":
        (snap / "model.safetensors").write_bytes(b"other")
    elif damage == "extra":
        (snap / "notes.txt").write_text("x", encoding="utf-8")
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


def test_nf4_record_replays_read_only_with_nf4_loader(tmp_path, heldout_dataset, monkeypatch, capsys):
    snap = tmp_path / "qwen"
    snap.mkdir()
    adapter = adapter_dir(tmp_path)
    record = nf4_record(evaluate.artifact_sha256(adapter))
    rec_path = tmp_path / "nf4.json"
    evaluate.write_record(record, rec_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    guard = Mock()
    nf4_loader = Mock(return_value=(oracle, NF4_RUNTIME, QWEN_TOKENS, guard))
    monkeypatch.setattr(evaluate, "validate_snapshot", lambda folder, files: None)
    monkeypatch.setattr(evaluate, "torch_scorer", lambda *a, **kw: pytest.fail("unquantized fallback"))
    monkeypatch.setattr(nf4, "load", nf4_loader)

    code = replay.main([str(rec_path), "--dataset", str(heldout_dataset),
                        "--snapshot", str(snap), "--adapter", str(adapter), "--nf4"])
    result = json.loads(capsys.readouterr().out)
    assert code == 0 and result["status"] == "match"
    assert result["base_profile"] == QWEN_PROFILE
    assert result["quantization"] == "nf4_double_fp16"
    nf4_loader.assert_called_once_with(
        snap, adapter, rec_path, evaluate.APPROVED_BASES[QWEN_PROFILE], evaluate.check_choice_boundaries,
    )
    guard.assert_called_once_with()
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_nf4_flag_must_match_record_quantization(profiled, invoke, tmp_path, monkeypatch):
    call, loader = invoke
    snap = snapshot(tmp_path)
    monkeypatch.setattr(evaluate, "validate_snapshot", lambda folder, files: None)
    code, result = call(nf4_record(), "--snapshot", str(snap))
    assert code == 2 and "--nf4" in result["reason"]
    code, result = call(profile_record(), "--snapshot", str(snap), "--nf4")
    assert code == 2 and "--nf4" in result["reason"]
    loader.assert_not_called()


@pytest.mark.parametrize("stage", ["load", "score", "guard"])
def test_nf4_refusal_is_reported_cleanly(tmp_path, heldout_dataset, monkeypatch, capsys, stage):
    snap = tmp_path / "qwen"
    snap.mkdir()
    rec_path = tmp_path / "nf4.json"
    evaluate.write_record(nf4_record(), rec_path)
    monkeypatch.setattr(evaluate, "validate_snapshot", lambda folder, files: None)

    if stage == "load":
        monkeypatch.setattr(nf4, "load", Mock(side_effect=nf4.Refused("ac_power_unconfirmed")))
    elif stage == "score":
        def bad_score(prompts):
            raise nf4.Refused("gpu_temperature")
        monkeypatch.setattr(nf4, "load", Mock(return_value=(bad_score, NF4_RUNTIME, QWEN_TOKENS, lambda: None)))
    else:
        bad_guard = Mock(side_effect=nf4.Refused("free_vram_below_threshold"))
        monkeypatch.setattr(nf4, "load", Mock(return_value=(oracle, NF4_RUNTIME, QWEN_TOKENS, bad_guard)))

    code = replay.main([str(rec_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap), "--nf4"])
    result = json.loads(capsys.readouterr().out)
    assert code == 2 and result["status"] == "refused"
    assert result["reason"].startswith("NF4 replay refused:")


def test_nf4_adapter_tampered_during_scoring_is_refused(tmp_path, heldout_dataset, monkeypatch, capsys):
    snap = tmp_path / "qwen"
    snap.mkdir()
    adapter = adapter_dir(tmp_path)
    rec_path = tmp_path / "nf4.json"
    evaluate.write_record(nf4_record(evaluate.artifact_sha256(adapter)), rec_path)
    monkeypatch.setattr(evaluate, "validate_snapshot", lambda folder, files: None)

    def tampering(prompts):
        (adapter / "adapter_model.safetensors").write_bytes(b"changed")
        return oracle(prompts)

    monkeypatch.setattr(nf4, "load", Mock(return_value=(tampering, NF4_RUNTIME, QWEN_TOKENS, lambda: None)))
    code = replay.main([str(rec_path), "--dataset", str(heldout_dataset),
                        "--snapshot", str(snap), "--adapter", str(adapter), "--nf4"])
    result = json.loads(capsys.readouterr().out)
    assert code == 2 and "Adapter digest differs" in result["reason"]
