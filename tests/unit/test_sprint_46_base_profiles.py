"""Sprint 46: approved base profiles for evaluation records (offline; a fake scorer stands in for models)."""

import datetime
import hashlib
import json
from pathlib import Path

import pytest

from experiments.adapter import evaluate as harness
from experiments.adapter import evidence as ev
from experiments.adapter import pilot
from nova.evaluation import run_record as rr
from nova.training.model_registry import ModelRegistry

ROWS = ev.generate()
BY_PROMPT = {row.prompt(): row for rows in ROWS.values() for row in rows}
GPU = {"device": "cuda:0 NVIDIA GeForce RTX 3050", "torch": "fake", "cuda": "12.6"}
# Synthetic profile for tests that need fixture files or a removable approval.
FAKE_FILES = {"config.json": b'{"model_type": "qwen2"}', "model.safetensors": b"weights",
              "tokenizer.json": b'{"model": {}}'}
FAKE = {
    "model_id": "Example/Fake-3B", "revision": "a" * 40,
    "files": {n: hashlib.sha256(b).hexdigest() for n, b in sorted(FAKE_FILES.items())},
    "choice_token_ids": [362, 425, 451],
}


def oracle(prompts):
    return [[1.0 if c == BY_PROMPT[p].choice else 0.0 for c in "ABN"] for p in prompts]


def clock():
    moments = iter([datetime.datetime(2026, 12, 21, 3, 0, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2026, 12, 21, 3, 0, 9, tzinfo=datetime.timezone.utc)])
    return lambda: next(moments)


def reseal(record):
    body = {k: v for k, v in record.items() if k not in ("run_id", "record_sha256")}
    digest = hashlib.sha256(rr.canonical(body)).hexdigest()
    return {**body, "run_id": digest[:24], "record_sha256": digest}


@pytest.fixture
def fake_profile(monkeypatch):
    monkeypatch.setitem(rr.APPROVED_BASES, "fake-3b", FAKE)
    monkeypatch.setitem(harness.APPROVED_BASES, "fake-3b", FAKE)
    return "fake-3b"


def run(profile=None, tokens=(330, 389, 442), split="test_ood"):
    return harness.evaluate(split, oracle, adapter_sha256=None, runtime=GPU, choice_token_ids=list(tokens),
                            clock=clock(), profile=profile)


def registry(tmp_path):
    reg = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")
    reg.register_initial_champion(model_id="base", base_model_name_or_path="base", overall_score=0.5)
    return reg


def snapshot(tmp_path, files=FAKE_FILES, name="snap"):
    folder = tmp_path / name
    folder.mkdir()
    for name, data in files.items():
        (folder / name).write_bytes(data)
    return folder


# ----------------------------------------------------------- definitions agree

def test_evaluator_and_verifier_profiles_agree():
    assert harness.APPROVED_BASES == rr.APPROVED_BASES
    legacy = rr.APPROVED_BASES[rr.LEGACY_PROFILE]
    assert {k: legacy[k] for k in ("revision", "files", "choice_token_ids")} == rr.PINNED_BASE
    assert legacy["revision"] == pilot.REVISION and legacy["files"] == pilot.HASHES
    assert rr.LEGACY_PROFILE == harness.DEFAULT_PROFILE


# ----------------------------------------------------------- verifier

def test_sprint_41_record_form_still_verifies_as_135m(heldout_dataset):
    record = run()
    assert "profile" not in record["base"]
    assert rr.verify_record(record, heldout_dataset) is record
    assert rr.base_profile(record["base"]) == rr.LEGACY_PROFILE


def test_135m_is_accepted_only_in_its_sprint_41_form(heldout_dataset):
    with pytest.raises(ValueError, match="without --base-profile"):
        run(profile=rr.LEGACY_PROFILE)
    record = run()
    record["base"] = {"profile": rr.LEGACY_PROFILE, **rr.APPROVED_BASES[rr.LEGACY_PROFILE]}
    with pytest.raises(rr.RunRecordError, match="not an approved evaluation base"):
        rr.verify_record(reseal(record), heldout_dataset)


def test_second_profile_verifies_end_to_end(fake_profile, heldout_dataset, tmp_path):
    record = run(profile=fake_profile, tokens=FAKE["choice_token_ids"])
    assert record["base"] == {"profile": fake_profile, **FAKE}
    rr.verify_record(record, heldout_dataset)
    path = tmp_path / "rec.json"
    harness.write_record(record, path)
    reg = registry(tmp_path)
    report = reg.import_evaluation(path, heldout_dataset, "cand-3b")
    reg.verify_report_record(report)


@pytest.mark.parametrize("change", [
    lambda b: b.update(model_id="Example/Other-3B"),
    lambda b: b.update(revision="b" * 40),
    lambda b: b["files"].update({"model.safetensors": "0" * 64}),
    lambda b: b["files"].pop("tokenizer.json"),
    lambda b: b["files"].update({"extra.bin": "0" * 64}),
    lambda b: b.update(choice_token_ids=[425, 362, 451]),
    lambda b: b.update(extra=True),
])
def test_any_field_mismatch_with_the_profile_is_refused(fake_profile, heldout_dataset, change):
    record = run(profile=fake_profile, tokens=FAKE["choice_token_ids"])
    change(record["base"])
    with pytest.raises(rr.RunRecordError, match="approved profile"):
        rr.verify_record(reseal(record), heldout_dataset)


@pytest.mark.parametrize("name", ["unknown-3b", 7, None])
def test_unknown_profile_is_refused(fake_profile, heldout_dataset, name):
    record = run(profile=fake_profile, tokens=FAKE["choice_token_ids"])
    record["base"]["profile"] = name
    with pytest.raises(rr.RunRecordError, match="not an approved evaluation base"):
        rr.verify_record(reseal(record), heldout_dataset)


def test_legacy_form_cannot_borrow_another_profiles_values(fake_profile, heldout_dataset):
    record = run(profile=fake_profile, tokens=FAKE["choice_token_ids"])
    record["base"] = {k: FAKE[k] for k in ("revision", "files", "choice_token_ids")}
    with pytest.raises(rr.RunRecordError, match="pinned evaluation inputs"):
        rr.verify_record(reseal(record), heldout_dataset)


def test_withdrawn_profile_fails_the_registry_audit(monkeypatch, heldout_dataset, tmp_path):
    monkeypatch.setitem(rr.APPROVED_BASES, "fake-3b", FAKE)
    monkeypatch.setitem(harness.APPROVED_BASES, "fake-3b", FAKE)
    record = run(profile="fake-3b", tokens=FAKE["choice_token_ids"])
    path = tmp_path / "rec.json"
    harness.write_record(record, path)
    reg = registry(tmp_path)
    report = reg.import_evaluation(path, heldout_dataset, "cand-3b")
    monkeypatch.delitem(rr.APPROVED_BASES, "fake-3b")
    with pytest.raises(rr.RunRecordError, match="not an approved evaluation base"):
        reg.verify_report_record(report)


# ----------------------------------------------------------- evaluator

def test_evaluator_refuses_ids_that_differ_from_the_profile(fake_profile):
    with pytest.raises(ValueError, match="differ from the base profile"):
        run(profile=fake_profile, tokens=[330, 389, 442])
    with pytest.raises(ValueError, match="Unknown base profile"):
        run(profile="unknown", tokens=FAKE["choice_token_ids"])


def test_snapshot_is_checked_before_torch(tmp_path, monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_torch(name, *args, **kwargs):
        if name in ("torch", "transformers"):
            raise AssertionError("torch imported before the snapshot check")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_torch)
    good = snapshot(tmp_path)
    harness.validate_snapshot(good, FAKE["files"])
    (good / "model.safetensors").write_bytes(b"other")
    for folder in [good, tmp_path / "missing"]:
        with pytest.raises(ValueError):
            harness.torch_scorer(None, base_dir=folder, files=FAKE["files"])
    extra = tmp_path / "extra"
    extra.mkdir()
    for name, data in FAKE_FILES.items():
        (extra / name).write_bytes(data)
    (extra / "notes.txt").write_text("x")
    with pytest.raises(ValueError, match="differ from the profile"):
        harness.torch_scorer(None, base_dir=extra, files=FAKE["files"])


def test_snapshot_symlinks_are_refused(tmp_path):
    folder = snapshot(tmp_path)
    real = tmp_path / "real.bin"
    real.write_bytes(FAKE_FILES["model.safetensors"])
    (folder / "model.safetensors").unlink()
    try:
        (folder / "model.safetensors").symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError, match="regular files"):
        harness.validate_snapshot(folder, FAKE["files"])


# ----------------------------------------------------------- proposing a profile

QWEN_CONFIG = dict(model_type="qwen2", architectures=["Qwen2ForCausalLM"], hidden_size=2048,
                   num_hidden_layers=36, intermediate_size=11008, num_attention_heads=16,
                   num_key_value_heads=2, vocab_size=151936, tie_word_embeddings=True)
QWEN_ID, QWEN_REV = "Example/Fake-Qwen2-3B", "c" * 40


def qwen_snapshot(tmp_path, extra=None, config=None):
    folder = tmp_path / "qwen"
    folder.mkdir()
    files = {"config.json": json.dumps(config or QWEN_CONFIG).encode(),
             "tokenizer_config.json": b'{"tokenizer_class": "Qwen2Tokenizer"}',
             "tokenizer.json": b"{}", "model.safetensors": b"offline fixture, not weights", **(extra or {})}
    for name, data in files.items():
        (folder / name).write_bytes(data)
    return folder, files


def seal(tmp_path, blobs, **over):
    body = {"model_id": QWEN_ID, "revision": QWEN_REV,
            "files": {n: {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in blobs.items()}}
    body.update(over)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(body))
    return path


def tokenizer_must_not_run(_):
    raise AssertionError("tokenizer ran before the snapshot gate refused")


def test_proposed_entry_lists_every_sealed_file_and_the_tokenizer_ids(tmp_path):
    snap, files = qwen_snapshot(tmp_path)
    entry = harness.propose_profile("qwen-3b-test", snap, seal(tmp_path, files), QWEN_ID, QWEN_REV,
                                    choice_ids=lambda _: [362, 425, 451])
    assert entry == {"qwen-3b-test": {
        "model_id": QWEN_ID, "revision": QWEN_REV, "choice_token_ids": [362, 425, 451],
        "files": {n: hashlib.sha256(b).hexdigest() for n, b in sorted(files.items())},
    }}


@pytest.mark.parametrize("extra, config", [
    ({"modeling_custom.py": b"print('x')"}, None),          # code file, even when sealed
    ({"pytorch_model.bin": b"pickle"}, None),                # pickle weights
    ({}, {**QWEN_CONFIG, "auto_map": {"AutoModel": "x.Y"}}),  # custom loader config
    ({}, {**QWEN_CONFIG, "architectures": ["LlamaForCausalLM"]}),
    ({}, {**QWEN_CONFIG, "num_hidden_layers": 4}),            # outside the 3B envelope
    ({"model.safetensors.index.json": b'{"weight_map": {"a": "model-00001-of-00002.safetensors"}}'}, None),
])
def test_sealed_but_disallowed_snapshots_never_reach_the_tokenizer(tmp_path, extra, config):
    snap, files = qwen_snapshot(tmp_path, extra=extra, config=config)
    with pytest.raises(ValueError):
        harness.propose_profile("qwen-3b-test", snap, seal(tmp_path, files), QWEN_ID, QWEN_REV,
                                choice_ids=tokenizer_must_not_run)


@pytest.mark.parametrize("over", [{"model_id": "Example/Other"}, {"revision": "b" * 40}, {"extra": 1},
                                  {"files": {}}])
def test_bad_manifests_never_reach_the_tokenizer(tmp_path, over):
    snap, files = qwen_snapshot(tmp_path)
    with pytest.raises(ValueError):
        harness.propose_profile("qwen-3b-test", snap, seal(tmp_path, files, **over), QWEN_ID, QWEN_REV,
                                choice_ids=tokenizer_must_not_run)


def test_tampered_or_extra_files_never_reach_the_tokenizer(tmp_path):
    snap, files = qwen_snapshot(tmp_path)
    manifest = seal(tmp_path, files)
    (snap / "model.safetensors").write_bytes(b"tampered")
    with pytest.raises(ValueError):
        harness.propose_profile("q", snap, manifest, QWEN_ID, QWEN_REV, choice_ids=tokenizer_must_not_run)
    (snap / "model.safetensors").write_bytes(files["model.safetensors"])
    (snap / "notes.txt").write_text("x")
    with pytest.raises(ValueError):
        harness.propose_profile("q", snap, manifest, QWEN_ID, QWEN_REV, choice_ids=tokenizer_must_not_run)


def test_manifest_inside_the_snapshot_is_refused(tmp_path):
    snap, files = qwen_snapshot(tmp_path)
    moved = snap / "manifest.json"
    seal(tmp_path, files).replace(moved)
    with pytest.raises(ValueError):
        harness.propose_profile("q", snap, moved, QWEN_ID, QWEN_REV, choice_ids=tokenizer_must_not_run)


def test_snapshot_changed_while_the_tokenizer_read_it_is_refused(tmp_path):
    snap, files = qwen_snapshot(tmp_path)

    def swap(folder):
        (folder / "tokenizer.json").write_bytes(b'{"changed": true}')
        return [362, 425, 451]

    with pytest.raises(ValueError, match="Incorrect base file"):
        harness.propose_profile("q", snap, seal(tmp_path, files), QWEN_ID, QWEN_REV, choice_ids=swap)


def test_bad_names_and_choice_ids_are_refused(tmp_path):
    snap, files = qwen_snapshot(tmp_path)
    manifest = seal(tmp_path, files)
    with pytest.raises(ValueError, match="Invalid"):
        harness.propose_profile("Bad Name", snap, manifest, QWEN_ID, QWEN_REV, choice_ids=lambda _: [1, 2, 3])
    with pytest.raises(ValueError, match="Invalid"):
        harness.propose_profile("q", snap, manifest, QWEN_ID, "abc", choice_ids=lambda _: [1, 2, 3])
    with pytest.raises(ValueError, match="distinct"):
        harness.propose_profile("q", snap, manifest, QWEN_ID, QWEN_REV, choice_ids=lambda _: [1, 1, 2])


def test_propose_cli_prints_the_entry_and_writes_nothing(tmp_path, capsys, monkeypatch):
    snap, files = qwen_snapshot(tmp_path)
    man = seal(tmp_path, files)
    monkeypatch.setattr(harness, "_tokenizer_choice_ids", lambda _: [362, 425, 451])
    before = sorted(p.name for p in tmp_path.rglob("*"))
    harness.main(["--propose-profile", "qwen-3b-test", "--snapshot", str(snap), "--manifest", str(man),
                  "--model-id", QWEN_ID, "--revision", QWEN_REV])
    out = capsys.readouterr()
    assert json.loads(out.out)["qwen-3b-test"]["choice_token_ids"] == [362, 425, 451]
    assert out.err.startswith("UNAPPROVED proposal")
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


# ----------------------------------------------------------- output location and publication

def test_new_record_inside_a_supplied_snapshot_is_refused(tmp_path):
    snap = snapshot(tmp_path)
    for target in [snap / "rec.json", snap / "new" / "deeper" / "rec.json", snap]:
        with pytest.raises(ValueError):
            harness.check_output_location(target, [snap])
    harness.check_output_location(tmp_path / "out" / "rec.json", [snap])


def test_record_through_a_link_into_the_snapshot_is_refused(tmp_path):
    snap = snapshot(tmp_path)
    link = tmp_path / "link"
    try:
        link.symlink_to(snap, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError):
        harness.check_output_location(link / "rec.json", [snap])


def test_base_changed_during_scoring_is_not_published(tmp_path, monkeypatch, fake_profile):
    snap = snapshot(tmp_path)

    def scorer_that_tampers(adapter, *, base_dir, files):
        def score(prompts):
            (base_dir / "model.safetensors").write_bytes(b"changed")
            return oracle(prompts)
        return score, dict(GPU), list(FAKE["choice_token_ids"])

    monkeypatch.setattr(harness, "torch_scorer", scorer_that_tampers)
    out = tmp_path / "records" / "rec.json"
    with pytest.raises(SystemExit, match="Base snapshot changed"):
        harness.main(["--split", "test_ood", "--out", str(out), "--base-profile", fake_profile,
                      "--snapshot", str(snap)])
    assert not out.exists()


def test_profile_evaluation_publishes_a_verifiable_record(tmp_path, monkeypatch, fake_profile, heldout_dataset):
    snap = snapshot(tmp_path)
    monkeypatch.setattr(harness, "torch_scorer",
                        lambda adapter, *, base_dir, files: (oracle, dict(GPU), list(FAKE["choice_token_ids"])))
    out = tmp_path / "records" / "rec.json"
    harness.main(["--split", "test_ood", "--out", str(out), "--base-profile", fake_profile,
                  "--snapshot", str(snap)])
    rr.verify_record(rr.load_record(out), heldout_dataset)


@pytest.mark.parametrize("argv", [
    ["--propose-profile", "x"],
    ["--split", "test_ood"],
    ["--split", "test_ood", "--out", "r.json", "--base-profile", "smollm2-135m"],
    ["--split", "test_ood", "--out", "r.json", "--base-profile", "nope", "--snapshot", "s"],
    ["--split", "test_ood", "--out", "r.json", "--base-profile", "smollm2-135m", "--snapshot", "s"],
])
def test_cli_argument_rules(argv):
    with pytest.raises(SystemExit):
        harness.main(argv)


def test_the_profile_name_is_in_the_record_digest(fake_profile):
    record = run(profile=fake_profile, tokens=FAKE["choice_token_ids"])
    renamed = {**record, "base": {**record["base"], "profile": "fake-3b-other"}}
    assert rr.record_digest(renamed) != record["record_sha256"]


def test_shipped_profiles_pin_the_verified_qwen_proposal_and_keep_legacy_default():
    assert set(rr.APPROVED_BASES) == {rr.LEGACY_PROFILE, "qwen2.5-3b"} == set(harness.APPROVED_BASES)
    assert harness.DEFAULT_PROFILE == "smollm2-135m"
    base = harness.profile_base("qwen2.5-3b")
    assert base["model_id"] == "Qwen/Qwen2.5-3B-Instruct"
    assert base["revision"] == "aa8e72537993ba99e69dfaafa59ed015b17504d1"
    assert base["choice_token_ids"] == [362, 425, 451]
    # Pin the complete offline proposal's filename-to-SHA256 map independently of both tables.
    files = json.dumps(base["files"], sort_keys=True, separators=(",", ":")).encode()
    assert hashlib.sha256(files).hexdigest() == "515cc4186a7431ffd2ae609f4d03157ebe3c23eb952d1a8e03cc835201d6620e"


def test_qwen_record_rejects_resealed_shard_substitution(heldout_dataset):
    record = run(profile="qwen2.5-3b", tokens=(362, 425, 451))
    assert rr.verify_record(record, heldout_dataset) is record
    files = record["base"]["files"]
    files["model-00002-of-00002.safetensors"] = files["model-00001-of-00002.safetensors"]
    with pytest.raises(rr.RunRecordError, match="approved profile"):
        rr.verify_record(reseal(record), heldout_dataset)


def test_qwen_refuses_legacy_choice_ids():
    with pytest.raises(ValueError, match="profile"):
        run(profile="qwen2.5-3b", tokens=(330, 389, 442))
