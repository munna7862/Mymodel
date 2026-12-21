"""Sprint 48: replay records for approved base profiles and guarded NF4 records."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from experiments.adapter import evaluate, nf4, replay
from nova.evaluation import run_record as rr
from tests.helpers.evaluation import (
    FAKE,
    TOKENS,
    adapter_dir,
    oracle,
    reseal,
    run,
    snapshot,
)

FAKE_TOKENS = list(FAKE["choice_token_ids"])
QWEN_PROFILE = "qwen2.5-3b"
QWEN_TOKENS = list(evaluate.APPROVED_BASES[QWEN_PROFILE]["choice_token_ids"])
NF4_SOURCE_SHA = hashlib.sha256(Path(nf4.__file__).read_bytes()).hexdigest()
NF4_RUNTIME = {
    "device": "cuda:0 NVIDIA GeForce RTX 3050 6GB Laptop GPU",
    "torch": "2.7.1+cu126",
    "cuda": "12.6",
    "bitsandbytes": "0.48.2",
    "batch_size": 1,
    "max_tokens": 512,
    "quantization": "nf4_double_fp16",
    "nf4_source_sha256": NF4_SOURCE_SHA,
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


def nf4_record(adapter=None, *, runtime=None, profile=QWEN_PROFILE, tokens=None):
    return evaluate.evaluate(
        "test_ood", oracle, adapter_sha256=adapter, runtime=NF4_RUNTIME if runtime is None else runtime,
        choice_token_ids=QWEN_TOKENS if tokens is None else tokens, profile=profile,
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


def test_nf4_mode_matches_module_constant():
    assert replay.NF4_MODE == nf4.MODE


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


def test_network_snapshot_path_is_refused(profiled, invoke):
    call, loader = invoke
    code, result = call(profile_record(), "--snapshot", "//server/share/snap")
    assert code == 2 and "Network paths" in result["reason"]
    loader.assert_not_called()


@pytest.mark.parametrize("with_adapter", [False, True])
def test_nf4_record_replays_read_only_with_nf4_loader(tmp_path, heldout_dataset, monkeypatch, capsys, with_adapter):
    snap = tmp_path / "qwen"
    snap.mkdir()
    adapter = adapter_dir(tmp_path) if with_adapter else None
    record = nf4_record(evaluate.artifact_sha256(adapter) if adapter else None)
    rec_path = tmp_path / "nf4.json"
    evaluate.write_record(record, rec_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    guard = Mock()
    nf4_loader = Mock(return_value=(oracle, NF4_RUNTIME, QWEN_TOKENS, guard))
    monkeypatch.setattr(evaluate, "validate_snapshot", lambda folder, files: None)
    monkeypatch.setattr(evaluate, "torch_scorer", lambda *a, **kw: pytest.fail("unquantized fallback"))
    monkeypatch.setattr(nf4, "load", nf4_loader)

    args = [str(rec_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap), "--nf4"]
    if adapter is not None:
        args.extend(["--adapter", str(adapter)])
    code = replay.main(args)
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
    nf4_loader = Mock()
    monkeypatch.setattr(evaluate, "validate_snapshot", lambda folder, files: None)
    monkeypatch.setattr(nf4, "load", nf4_loader)
    code, result = call(nf4_record(), "--snapshot", str(snap))
    assert code == 2 and "--nf4" in result["reason"]
    code, result = call(profile_record(), "--snapshot", str(snap), "--nf4")
    assert code == 2 and "--nf4" in result["reason"]
    loader.assert_not_called()
    nf4_loader.assert_not_called()


def test_nf4_source_sha_drift_and_runtime_mismatch_refused(tmp_path, heldout_dataset, monkeypatch, capsys):
    snap = tmp_path / "qwen"
    snap.mkdir()
    monkeypatch.setattr(evaluate, "validate_snapshot", lambda folder, files: None)

    drifted = nf4_record(runtime={**NF4_RUNTIME, "nf4_source_sha256": "0" * 64})
    drifted_path = tmp_path / "drifted.json"
    evaluate.write_record(drifted, drifted_path)
    nf4_loader = Mock()
    monkeypatch.setattr(nf4, "load", nf4_loader)
    code = replay.main([str(drifted_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap), "--nf4"])
    result = json.loads(capsys.readouterr().out)
    assert code == 2 and "nf4_source_sha256" in result["reason"]
    nf4_loader.assert_not_called()

    ok_path = tmp_path / "ok.json"
    evaluate.write_record(nf4_record(), ok_path)
    bad_rt = {**NF4_RUNTIME, "quantization": "fp16"}
    monkeypatch.setattr(nf4, "load", Mock(return_value=(oracle, bad_rt, QWEN_TOKENS, lambda: None)))
    code = replay.main([str(ok_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap), "--nf4"])
    result = json.loads(capsys.readouterr().out)
    assert code == 2 and "runtime metadata differs" in result["reason"]


def test_nf4_non_qwen_profile_and_missing_quantization_refused(profiled, invoke, tmp_path):
    call, loader = invoke
    snap = snapshot(tmp_path)
    bad_profile = nf4_record(profile="fake-3b", tokens=FAKE_TOKENS)
    code, result = call(bad_profile, "--snapshot", str(snap), "--nf4")
    assert code == 2 and "NF4" in result["reason"]
    missing_quant = {k: v for k, v in NF4_RUNTIME.items() if k != "quantization"}
    code, result = call(reseal(nf4_record(runtime=missing_quant)), "--snapshot", str(snap), "--nf4")
    assert code == 2 and "NF4" in result["reason"]
    loader.assert_not_called()


def test_nf4_real_snapshot_validation_and_tamper_during_scoring(tmp_path, heldout_dataset, monkeypatch, capsys):
    qwen_files = evaluate.APPROVED_BASES[QWEN_PROFILE]["files"]
    fake_files = {name: f"data-{name}".encode() for name in qwen_files}
    fake_hashes = {name: hashlib.sha256(blob).hexdigest() for name, blob in fake_files.items()}
    monkeypatch.setitem(evaluate.APPROVED_BASES, QWEN_PROFILE, {
        **evaluate.APPROVED_BASES[QWEN_PROFILE], "files": fake_hashes,
    })
    monkeypatch.setitem(rr.APPROVED_BASES, QWEN_PROFILE, {
        **rr.APPROVED_BASES[QWEN_PROFILE], "files": fake_hashes,
    })
    snap = snapshot(tmp_path, files=fake_files, name="qwen")
    rec_path = tmp_path / "nf4.json"
    evaluate.write_record(nf4_record(), rec_path)

    def tampering(prompts):
        (snap / "config.json").write_bytes(b"tampered")
        return oracle(prompts)

    monkeypatch.setattr(nf4, "load", Mock(return_value=(tampering, NF4_RUNTIME, QWEN_TOKENS, lambda: None)))
    code = replay.main([str(rec_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap), "--nf4"])
    result = json.loads(capsys.readouterr().out)
    assert code == 2 and "snapshot differs" in result["reason"]

    nf4_loader = Mock()
    monkeypatch.setattr(nf4, "load", nf4_loader)
    code = replay.main([str(rec_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap), "--nf4"])
    result = json.loads(capsys.readouterr().out)
    assert code == 2 and "snapshot differs" in result["reason"]
    nf4_loader.assert_not_called()


def test_nf4_wrong_tokens_mismatch_and_adapter_mismatch(tmp_path, heldout_dataset, monkeypatch, capsys):
    snap = tmp_path / "qwen"
    snap.mkdir()
    monkeypatch.setattr(evaluate, "validate_snapshot", lambda folder, files: None)
    rec_path = tmp_path / "nf4.json"
    evaluate.write_record(nf4_record(), rec_path)

    monkeypatch.setattr(nf4, "load", Mock(return_value=(oracle, NF4_RUNTIME, TOKENS, lambda: None)))
    code = replay.main([str(rec_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap), "--nf4"])
    assert code == 2 and "choice tokens differ" in json.loads(capsys.readouterr().out)["reason"]

    monkeypatch.setattr(
        nf4, "load", Mock(return_value=(lambda p: [[1.0, 0.0, 0.0]] * len(p), NF4_RUNTIME, QWEN_TOKENS, lambda: None)),
    )
    code = replay.main([str(rec_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap), "--nf4"])
    result = json.loads(capsys.readouterr().out)
    assert code == 1 and result["status"] == "mismatch" and result["mismatches"]

    adapter = adapter_dir(tmp_path)
    code = replay.main([str(rec_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap),
                        "--adapter", str(adapter), "--nf4"])
    assert code == 2 and "base-only" in json.loads(capsys.readouterr().out)["reason"]


@pytest.mark.parametrize("stage,code_name", [
    ("load", "ac_power_unconfirmed"),
    ("score", "gpu_temperature"),
    ("guard", "free_vram_below_threshold"),
])
def test_nf4_refusal_is_reported_cleanly(tmp_path, heldout_dataset, monkeypatch, capsys, stage, code_name):
    snap = tmp_path / "qwen"
    snap.mkdir()
    rec_path = tmp_path / "nf4.json"
    evaluate.write_record(nf4_record(), rec_path)
    monkeypatch.setattr(evaluate, "validate_snapshot", lambda folder, files: None)

    if stage == "load":
        monkeypatch.setattr(nf4, "load", Mock(side_effect=nf4.Refused(code_name)))
    elif stage == "score":
        def bad_score(prompts):
            raise nf4.Refused(code_name)
        monkeypatch.setattr(nf4, "load", Mock(return_value=(bad_score, NF4_RUNTIME, QWEN_TOKENS, lambda: None)))
    else:
        bad_guard = Mock(side_effect=nf4.Refused(code_name))
        monkeypatch.setattr(nf4, "load", Mock(return_value=(oracle, NF4_RUNTIME, QWEN_TOKENS, bad_guard)))

    code = replay.main([str(rec_path), "--dataset", str(heldout_dataset), "--snapshot", str(snap), "--nf4"])
    result = json.loads(capsys.readouterr().out)
    assert code == 2 and result["status"] == "refused"
    assert result["reason"] == f"NF4 replay refused: {code_name}"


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
