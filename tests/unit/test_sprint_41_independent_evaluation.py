"""Sprint 41: independent evaluation records, their verifier and the registry cross-check.

A fake scorer stands in for the model, so the whole path runs offline without torch.
"""

import ast
import datetime
import hashlib
import json
import random
from pathlib import Path

import pytest

from experiments.adapter import evaluate as harness
from experiments.adapter import evidence as ev
from nova.evaluation import run_record as rr
from nova.evaluation.evaluator import CandidateComparisonReport, EvaluationVerdict
from nova.training.model_registry import ModelRegistry, PromotionControlError, artifact_sha256
from nova.training.promotion import PromotionEngine, PromotionVerdict

GPU = {"device": "cuda:0 NVIDIA GeForce RTX 3050", "torch": "fake", "cuda": "12.6"}
ROWS = ev.generate()
BY_PROMPT = {row.prompt(): row for rows in ROWS.values() for row in rows}


def oracle(prompts):
    return [[1.0 if c == BY_PROMPT[p].choice else 0.0 for c in "ABN"] for p in prompts]


def always_a(prompts):
    return [[1.0, 0.0, 0.0] for _ in prompts]


def ticking_clock():
    moments = iter([datetime.datetime(2026, 12, 20, 18, 0, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2026, 12, 20, 18, 0, 5, tzinfo=datetime.timezone.utc)])
    return lambda: next(moments)


TOKENS = [330, 389, 442]


def run(split="test_ood", scorer=oracle, adapter=None, runtime=GPU, tokens=TOKENS):
    return harness.evaluate(split, scorer, adapter_sha256=adapter, runtime=runtime,
                            choice_token_ids=tokens, clock=ticking_clock())


def reseal(record):
    """Re-digest a tampered record, as an attacker editing the file would."""
    body = {k: v for k, v in record.items() if k not in ("run_id", "record_sha256")}
    digest = hashlib.sha256(rr.canonical(body)).hexdigest()
    return {**body, "run_id": digest[:24], "record_sha256": digest}


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ds") / "evidence"
    ev.export(folder)
    return folder


def adapter_dir(tmp_path, name="cand", payload=b"weights"):
    folder = tmp_path / name
    folder.mkdir()
    (folder / "adapter_model.safetensors").write_bytes(payload)
    (folder / "adapter_config.json").write_text('{"r": 8}', encoding="utf-8")
    return folder


# ---------------------------------------------------------------- shared definitions agree

def test_pinned_inputs_match_their_sources():
    from experiments.adapter import pilot
    assert rr.PINNED_SPLITS == ev.PINNED_TESTS
    assert rr.PINNED_PROMPTS == harness.PINNED_PROMPTS
    assert {s: harness.prompts_sha256(ROWS[s]) for s in rr.PINNED_PROMPTS} == rr.PINNED_PROMPTS
    assert rr.PINNED_BASE["revision"] == pilot.REVISION and rr.PINNED_BASE["files"] == pilot.HASHES
    report = json.loads(Path("reports/sprint_37_learning.json").read_text(encoding="utf-8"))
    assert rr.PINNED_BASE["choice_token_ids"] == report["tokens"]


def test_artifact_digest_matches_registry(tmp_path):
    folder = adapter_dir(tmp_path)
    (folder / "sub").mkdir()
    (folder / "sub" / "x.txt").write_text("y", encoding="utf-8")
    assert harness.artifact_sha256(folder) == artifact_sha256(folder)
    assert harness.artifact_sha256(folder / "adapter_config.json") == artifact_sha256(folder / "adapter_config.json")


def test_independent_scoring_matches_sprint_38(dataset):
    rng = random.Random(41)
    for split in ("test_iid", "test_ood"):
        rows = ROWS[split]
        dicts = json.loads((dataset / f"{split}.json").read_bytes())
        for _ in range(5):
            preds = [{"id": r.id, "choice": rng.choice("ABN")} for r in rows]
            assert rr.canonical(rr.score_split(dicts, {p["id"]: p["choice"] for p in preds})) == \
                rr.canonical(ev.score(rows, preds))


# ---------------------------------------------------------------- harness

def test_harness_is_independent_of_the_trainer():
    tree = ast.parse(Path(harness.__file__).read_text(encoding="utf-8"))
    imported = {getattr(n, "module", None) or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any("learn" in m or "diagnostics" in m for m in imported)
    text = Path(harness.__file__).read_text(encoding="utf-8")
    for forbidden in ("save_pretrained", "backward(", "optimizer", "requires_grad_(True)"):
        assert forbidden not in text


@pytest.mark.parametrize("split", ["train", "validation", "test"])
def test_only_frozen_held_out_splits(split):
    with pytest.raises(ValueError, match="held-out"):
        run(split=split)


@pytest.mark.parametrize("bad", [lambda p: [[1.0, 0.0]] * len(p), lambda p: [[1.0, 0.0, 0.0]] * (len(p) - 1),
                                 lambda p: [[float("nan"), 0.0, 0.0]] * len(p)])
def test_scorer_output_is_validated(bad):
    with pytest.raises(ValueError, match="finite"):
        run(scorer=bad)


def test_oracle_and_constant_records_score_as_expected():
    good = run(scorer=oracle)
    assert all(s["complete_groups"] == 1 for s in good["scores"].values())
    const = run(scorer=always_a)
    assert all(s["complete_groups"] == 0 for s in const["scores"].values())
    assert good["run_id"] == good["record_sha256"][:24]


def test_record_is_written_once_and_canonically(tmp_path):
    record = run()
    path = tmp_path / "r.json"
    harness.write_record(record, path)
    assert path.read_bytes() == rr.canonical(record)
    with pytest.raises(ValueError, match="already exists"):
        harness.write_record(record, path)


# ---------------------------------------------------------------- verifier

def test_genuine_record_verifies(dataset):
    record = run(adapter="ab" * 32)
    assert rr.verify_record(json.loads(json.dumps(record)), dataset) is not None
    report = rr.report_from_record(record, "cand")
    assert report.evidence_source == "controlled_evaluation"
    assert report.model_artifact_sha256 == "ab" * 32
    assert report.evaluation_device == GPU["device"]
    assert report.dimension_scores[rr.SOURCE_SELECTION].score == 1.0
    assert report.total_duration_ms == 5000.0


def _flip_first(record):
    first = record["predictions"][0]
    first["choice"] = "N" if first["choice"] != "N" else "A"


@pytest.mark.parametrize("tamper,message", [
    (lambda r: _flip_first(r), "Recorded scores"),
    (lambda r: r["scores"]["conflict"].update(accuracy=0.123), "Recorded scores"),
    (lambda r: r["predictions"].pop(), "cover exactly"),
    (lambda r: r["predictions"].append(dict(r["predictions"][0])), "duplicated"),
    (lambda r: r["benchmark"].update(split="test_iid"), "frozen held-out"),
    (lambda r: r["benchmark"].update(split="train"), "frozen held-out"),
    (lambda r: r["runtime"].update(device=" "), "device"),
    (lambda r: r.update(finished_utc=r["started_utc"]), "finish after"),
    (lambda r: r.update(adapter_sha256="not-a-digest"), "Adapter digest"),
    (lambda r: r["evaluator"].update(name="someone.else"), "Evaluator identity"),
    (lambda r: r["benchmark"].update(prompts_sha256="0" * 64), "frozen held-out"),
    (lambda r: r["base"].update(choice_token_ids=[389, 330, 442]), "choice tokens"),
    (lambda r: r["base"].update(choice_token_ids=[330, 389, 999]), "choice tokens"),
    (lambda r: r["base"].update(revision="0" * 40), "pinned evaluation inputs"),
    (lambda r: r["base"]["files"].update({"model.safetensors": "0" * 64}), "pinned evaluation inputs"),
    (lambda r: r.update(extra="private text"), "schema"),
])
def test_tampered_records_fail_even_when_resealed(dataset, tamper, message):
    record = json.loads(json.dumps(run()))
    tamper(record)
    with pytest.raises(rr.RunRecordError, match=message) as err:
        rr.verify_record(reseal(record), dataset)
    assert "private text" not in str(err.value)


def test_edited_record_without_reseal_fails_self_digest(dataset):
    record = json.loads(json.dumps(run()))
    _flip_first(record)
    with pytest.raises(rr.RunRecordError, match="self-digest"):
        rr.verify_record(record, dataset)


def test_split_file_must_match_pin(dataset, tmp_path):
    copy = tmp_path / "copy"
    copy.mkdir()
    rows = json.loads((dataset / "test_ood.json").read_bytes())
    rows[0]["choice"] = "N" if rows[0]["choice"] != "N" else "A"
    (copy / "test_ood.json").write_bytes(rr.canonical(rows))
    with pytest.raises(rr.RunRecordError, match="pinned digest"):
        rr.verify_record(run(), copy)


# ---------------------------------------------------------------- registry cross-check

def _registry(tmp_path):
    reg = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champion")
    reg.register_initial_champion(model_id="base", base_model_name_or_path="base", overall_score=0.5)
    return reg


def _import(reg, tmp_path, dataset, record, name):
    path = tmp_path / f"{record['run_id']}.json"
    harness.write_record(record, path)
    return reg.import_evaluation(path, dataset, name)


def test_import_stores_verified_record_and_report_round_trips(tmp_path, dataset):
    reg = _registry(tmp_path)
    report = _import(reg, tmp_path, dataset, run(scorer=always_a), "base")
    assert (tmp_path / "registry" / "evaluations" / f"{report.report_id[5:]}.json").exists()
    reg.verify_report_record(report)


def test_import_refuses_unverifiable_record(tmp_path, dataset):
    reg = _registry(tmp_path)
    record = json.loads(json.dumps(run()))
    _flip_first(record)
    path = tmp_path / "bad.json"
    path.write_bytes(rr.canonical(reseal(record)))
    with pytest.raises(rr.RunRecordError):
        reg.import_evaluation(path, dataset, "cand")
    assert not (tmp_path / "registry" / "evaluations").exists() or \
        not any((tmp_path / "registry" / "evaluations").iterdir())


@pytest.mark.parametrize("field,value", [("evaluation_device", "cuda:1 Other"), ("overall_score", 1.0),
                                         ("model_artifact_sha256", "cd" * 32)])
def test_report_must_equal_its_record(tmp_path, dataset, field, value):
    reg = _registry(tmp_path)
    report = _import(reg, tmp_path, dataset, run(scorer=always_a), "base")
    setattr(report, field, value)
    with pytest.raises(rr.RunRecordError, match="differs"):
        reg.verify_report_record(report)


@pytest.mark.asyncio
async def test_hand_built_controlled_reports_cannot_promote(tmp_path, dataset):
    """Claiming evidence_source='controlled_evaluation' is not enough; activation stays disabled."""
    from tests.unit.test_sprint_42_promotion_controls import compare, report
    reg = _registry(tmp_path)
    folder = adapter_dir(tmp_path)
    cmp = compare(report("base", 0.80), report("cand", 0.90))
    cmp.candidate_report.model_artifact_sha256 = artifact_sha256(folder)
    decision = PromotionEngine().evaluate(cmp)
    assert decision.is_promoted  # the policy alone would accept these hand-built reports
    with pytest.raises(PromotionControlError, match="activation is disabled"):
        await reg.promote_candidate(
            candidate_id="cand", base_model_name_or_path="base", comparison=cmp,
            promotion_decision=decision, adapter_path=str(folder),
            adapter_hash=artifact_sha256(folder), approved_by="munna",
        )
    assert reg.get_active_champion().version == "v1"


@pytest.mark.asyncio
async def test_resealed_fabricated_record_still_cannot_activate(tmp_path, dataset):
    """Anyone who can write a record can recompute its digest: a fabricated, perfectly scoring record
    imports as reproducible-looking evidence but never activates a candidate."""
    from tests.unit.test_sprint_42_promotion_controls import compare, report
    reg = _registry(tmp_path)
    folder = adapter_dir(tmp_path)
    fabricated = reseal(json.loads(json.dumps(run(scorer=oracle, adapter=artifact_sha256(folder)))))
    path = tmp_path / "fabricated.json"
    path.write_bytes(rr.canonical(fabricated))
    imported = reg.import_evaluation(path, dataset, "cand")
    reg.verify_report_record(imported)  # passes the audit check: it is internally consistent
    cmp = compare(report("base", 0.80, duration=5000.0), report("cand", 0.90))
    cmp.candidate_report = imported.model_copy(update={"dimension_scores": cmp.candidate_report.dimension_scores,
                                                       "overall_score": 0.90})
    cmp.champion_report.benchmark_hash = cmp.benchmark_hash = imported.benchmark_hash
    with pytest.raises(PromotionControlError, match="activation is disabled"):
        await reg.promote_candidate(
            candidate_id="cand", base_model_name_or_path="base", comparison=cmp,
            promotion_decision=PromotionEngine().evaluate(cmp), adapter_path=str(folder),
            adapter_hash=artifact_sha256(folder), approved_by="munna",
        )
    assert reg.get_active_champion().version == "v1"


def test_benchmark_alone_never_makes_an_adapter_promotable(tmp_path, dataset):
    """The Sprint 38 benchmark covers source selection only, so critical dimensions stay missing."""
    reg = _registry(tmp_path)
    folder = adapter_dir(tmp_path)
    champ = _import(reg, tmp_path, dataset, run(scorer=always_a), "base")
    cand = _import(reg, tmp_path, dataset, run(scorer=oracle, adapter=artifact_sha256(folder)), "cand")
    cmp = CandidateComparisonReport(
        candidate_model="cand", champion_model="base", benchmark_hash=cand.benchmark_hash,
        candidate_score=cand.overall_score, champion_score=champ.overall_score,
        overall_delta=cand.overall_score - champ.overall_score, overall_relative_delta_pct=0.0,
        dimension_deltas={}, candidate_hard_fails=0, champion_hard_fails=0,
        verdict=EvaluationVerdict.PROMOTABLE, candidate_report=cand, champion_report=champ,
    )
    decision = PromotionEngine().evaluate(cmp)
    assert decision.verdict == PromotionVerdict.INCONCLUSIVE
    assert any("factuality" in r for r in decision.rejection_reasons)


# ---------------------------------------------------------------- Kira's review of d33b296

def test_rendering_change_is_refused_before_inference(monkeypatch):
    original = ev.Row.prompt
    monkeypatch.setattr(ev.Row, "prompt", lambda self: original(self).replace("neither", "none"))
    called = []
    with pytest.raises(ValueError, match="Rendered prompts"):
        harness.evaluate("test_ood", lambda p: called.append(1) or oracle(p), adapter_sha256=None,
                         runtime=GPU, choice_token_ids=TOKENS)
    assert not called


def _fake_encoder(bad_prompt=None):
    ids = {"A": 330, "B": 389, "N": 442}

    def encode(text):
        stripped = text.strip()
        if stripped in ids:
            return [ids[stripped]]
        for c in "ABN":
            if text.endswith(" " + c) and len(text) > 2:
                prompt = text[:-2]
                if prompt == bad_prompt and c == "N":
                    return [len(prompt), 7, ids[c]]  # the choice merges with the prompt's last token
                return [len(prompt), ids[c]]
        return [len(text)]
    return encode


def test_choice_boundaries_checked_in_context():
    prompts = [r.prompt() for r in ROWS["test_ood"][:5]]
    assert harness.check_choice_boundaries(_fake_encoder(), prompts) == TOKENS
    with pytest.raises(ValueError, match="boundary"):
        harness.check_choice_boundaries(_fake_encoder(bad_prompt=prompts[3]), prompts)


def test_adapter_must_be_the_two_file_directory(tmp_path):
    folder = adapter_dir(tmp_path)
    harness.require_adapter_shape(folder)
    (folder / "README.md").write_text("card")
    with pytest.raises(ValueError, match="exactly"):
        harness.require_adapter_shape(folder)
    with pytest.raises(ValueError, match="exactly"):
        harness.require_adapter_shape(folder / "adapter_config.json")


def test_record_path_inside_a_model_input_is_refused(tmp_path):
    base, folder = tmp_path / "base", adapter_dir(tmp_path)
    base.mkdir()
    for inside in (folder / "r.json", base / "sub" / "r.json", folder):
        with pytest.raises(ValueError, match="outside"):
            harness.check_output_location(inside, [base, folder])
    harness.check_output_location(tmp_path / "runs" / "r.json", [base, folder])


def test_concurrent_writers_never_clobber(tmp_path):
    import threading
    first, second = run(scorer=oracle), run(scorer=always_a)
    path = tmp_path / "r.json"
    errors = []

    def write(record):
        try:
            harness.write_record(record, path)
        except ValueError as e:
            errors.append(e)

    threads = [threading.Thread(target=write, args=(rec,)) for rec in (first, second) * 4]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(errors) == 7
    assert path.read_bytes() in (rr.canonical(first), rr.canonical(second))
    assert [p.name for p in tmp_path.iterdir()] == ["r.json"]


def test_failed_publish_leaves_nothing(tmp_path, monkeypatch):
    def broken_link(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(harness.os, "link", broken_link)
    with pytest.raises(OSError):
        harness.write_record(run(), tmp_path / "r.json")
    assert list(tmp_path.iterdir()) == []


def test_import_never_replaces_a_stored_record(tmp_path, dataset):
    reg = _registry(tmp_path)
    record = run(scorer=always_a)
    stored = tmp_path / "registry" / "evaluations" / f"{record['run_id']}.json"
    stored.parent.mkdir(parents=True)
    stored.write_bytes(b"something else")
    path = tmp_path / "in.json"
    harness.write_record(record, path)
    with pytest.raises(rr.RunRecordError, match="already stored"):
        reg.import_evaluation(path, dataset, "base")
    assert stored.read_bytes() == b"something else"
    assert [p.name for p in stored.parent.iterdir()] == [stored.name]
