"""CLI-level replay checks with Sprint 41 fixtures. No torch, model or registry."""
import json
from unittest.mock import Mock

import pytest

from experiments.adapter import evaluate, replay
from tests.unit.test_sprint_41_independent_evaluation import (
    TOKENS, adapter_dir, always_a, oracle, reseal, run,
)


@pytest.fixture
def invoke(tmp_path, heldout_dataset, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    loader = Mock(return_value=(oracle, {"device": "fixture"}, TOKENS))
    monkeypatch.setattr(evaluate, "torch_scorer", loader)

    def call(record, adapter=None, dataset=heldout_dataset):
        path = tmp_path / "record.json"
        evaluate.write_record(record, path)
        args = [str(path), "--dataset", str(dataset)]
        if adapter is not None:
            args.extend(["--adapter", str(adapter)])
        before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
        code = replay.main(args)
        captured = capsys.readouterr()
        assert not captured.err
        assert path.read_bytes() == before[path]
        assert {p for p in tmp_path.rglob("*") if p.is_file()} == set(before)
        return code, json.loads(captured.out)

    return call, loader


@pytest.mark.parametrize("adapted", [False, True])
def test_match_uses_ids_and_current_device(invoke, tmp_path, adapted):
    call, loader = invoke
    adapter = adapter_dir(tmp_path) if adapted else None
    digest = evaluate.artifact_sha256(adapter) if adapted else None
    record = run(split="test_iid" if adapted else "test_ood", adapter=digest)
    record["predictions"].reverse()
    record = reseal(record)
    code, result = call(record, adapter)
    assert code == 0 and result["status"] == "match"
    assert result["device"] == "fixture" and result["run_id"] == record["run_id"]
    assert result["compared"] == len(record["predictions"]) and result["mismatches"] == []
    loader.assert_called_once_with(adapter)
    if adapted:
        assert evaluate.artifact_sha256(adapter) == digest


@pytest.mark.parametrize("triple,choice,margin", [
    ([0.5, 0.75, -1.0], "B", 0.25),
    ([0.0, 1.0, 1.0], "B", 0.0),
])
def test_one_change_and_earliest_tie(invoke, triple, choice, margin):
    call, loader = invoke
    record = run(scorer=always_a)

    # All other positions tie three ways. The harness must choose A.
    def scores(prompts):
        return [[1.0, 1.0, 1.0] for _ in prompts[:-1]] + [triple]

    loader.return_value = scores, {"device": "fixture"}, TOKENS
    code, result = call(record)
    assert code == 1 and result["status"] == "mismatch"
    assert result["compared"] == len(record["predictions"])
    assert result["mismatches"] == [{
        "id": record["predictions"][-1]["id"], "recorded": "A", "replayed": choice, "margin": margin,
    }]


@pytest.mark.parametrize("problem", ["digest", "scores", "profile", "prompts", "split"])
def test_invalid_inputs_refused_before_model_load(invoke, tmp_path, heldout_dataset, problem):
    call, loader = invoke
    record = run()
    dataset = heldout_dataset
    if problem == "digest":
        record["record_sha256"] = "0" * 64
    elif problem == "scores":
        record["scores"] = {}
    elif problem == "profile":
        record["base"]["profile"] = "unsupported"
    elif problem == "prompts":
        record["benchmark"]["prompts_sha256"] = "0" * 64
    else:
        dataset = tmp_path
        (dataset / "test_ood.json").write_bytes(b"[]")
    code, result = call(record if problem == "digest" else reseal(record), dataset=dataset)
    assert code == 2 and result["status"] == "refused"
    if problem == "profile":  # Sprint 48: unknown profiles are refused by the shared verifier
        assert "not an approved evaluation base" in result["reason"]
    loader.assert_not_called()


@pytest.mark.parametrize("problem", ["missing", "unexpected", "digest", "shape", "empty"])
def test_adapter_contract_precedes_model_load(invoke, tmp_path, problem):
    call, loader = invoke
    adapter = adapter_dir(tmp_path)
    if problem == "empty":
        (adapter / "adapter_model.safetensors").write_bytes(b"")
    digest = evaluate.artifact_sha256(adapter)
    if problem == "unexpected":
        digest = None
    elif problem == "missing":
        adapter = None
    elif problem == "digest":
        (adapter / "adapter_model.safetensors").write_bytes(b"replacement")
    elif problem == "shape":
        (adapter / "extra").touch()
        digest = evaluate.artifact_sha256(adapter)
    code, result = call(run(adapter=digest), adapter)
    assert code == 2 and result["status"] == "refused"
    loader.assert_not_called()


def test_changed_adapter_after_scoring_is_refused(invoke, tmp_path):
    call, loader = invoke
    adapter = adapter_dir(tmp_path)
    record = run(adapter=evaluate.artifact_sha256(adapter))

    def swap(prompts):
        scores = oracle(prompts)
        (adapter / "adapter_model.safetensors").write_bytes(b"changed")
        return scores

    loader.return_value = swap, {"device": "fixture"}, TOKENS
    code, result = call(record, adapter)
    assert code == 2 and "digest" in result["reason"]


def test_wrong_token_order_prevents_scoring(invoke):
    call, loader = invoke
    scorer = Mock()
    loader.return_value = scorer, {"device": "fixture"}, TOKENS[::-1]
    code, result = call(run())
    assert code == 2 and "tokens" in result["reason"]
    scorer.assert_not_called()


@pytest.mark.parametrize("bad", [[float("nan"), 0, 0], [-1e308, 1e308, -1e308]])
def test_nonfinite_logit_or_margin_is_refused(invoke, bad):
    call, loader = invoke
    loader.return_value = lambda prompts: [bad] * len(prompts), {"device": "fixture"}, TOKENS
    code, result = call(run(scorer=always_a))
    assert code == 2 and result["status"] == "refused"


def test_all_mismatches_are_reported_by_id(invoke):
    call, loader = invoke
    record = run(scorer=always_a)
    record["predictions"].reverse()
    loader.return_value = lambda prompts: [[0, 1, 3]] * len(prompts), {"device": "fixture"}, TOKENS
    code, result = call(reseal(record))
    assert code == 1
    assert {row["id"] for row in result["mismatches"]} == {row["id"] for row in record["predictions"]}
    assert all(row["margin"] == 2 and row["replayed"] == "N" for row in result["mismatches"])


def test_output_option_is_refused(tmp_path, capsys):
    out = tmp_path / "out.json"
    assert replay.main(["record.json", "--dataset", str(tmp_path), "--out", str(out)]) == 2
    captured = capsys.readouterr()
    assert not captured.err and json.loads(captured.out)["status"] == "refused"
    assert not out.exists()
