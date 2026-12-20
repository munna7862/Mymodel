"""The default suite never imports the optional GPU stack."""
from collections import Counter
import json
from pathlib import Path

import pytest

from experiments.adapter.pilot import Sample, cases, compare, exclusive_run, validate_files


def test_disjoint_balanced_cases():
    train, test = cases()
    assert len(train) == 48 and len(test) == 18
    assert {x.question for x in train}.isdisjoint(x.question for x in test)
    for examples in (train, test):
        assert len({x.question for x in examples}) == len(examples)
        assert Counter(x.label for x in examples) == dict.fromkeys("ABN", len(examples) // 3)
        for x in examples:
            subject = x.question.split()[2]
            assert (subject in x.first) == (x.label == "A")
            assert (subject in x.second) == (x.label == "B")


def test_regressions_remain_visible():
    _, test = cases()
    labels = "".join(x.label for x in test)
    stats = compare(labels, labels, "N" * len(labels))
    assert stats["regressions"] == 12 and stats["gains"] == 0
    assert stats["baseline"]["accuracy"] == 1
    assert stats["candidate"]["source_accuracy"] == 0
    assert stats["candidate"]["abstention_recall"] == 1
    assert compare(labels, "A" * len(labels), labels)["gains"] == 12
    for bad in ("", "X" * len(labels), labels[:-1]):
        with pytest.raises(ValueError):
            compare(labels, bad, labels)


@pytest.mark.parametrize("bad", [dict(ac=False), dict(temp=78), dict(free_ram=4095),
                                 dict(free_vram=1535), dict(temp=float("nan")), dict(temp=None)])
def test_guard_rejects_pressure_and_missing_telemetry(bad):
    good = dict(ac=True, temp=45, free_ram=5000, free_vram=4300)
    Sample(**good).check()
    with pytest.raises(RuntimeError):
        Sample(**(good | bad)).check()


def test_exclusive_atomic_output(tmp_path):
    target = tmp_path / "trial"
    with pytest.raises(RuntimeError):
        with exclusive_run(target) as staging:
            (staging / "partial").touch()
            with pytest.raises(RuntimeError):
                with exclusive_run(tmp_path / "other"):
                    pytest.fail("second worker admitted")
            raise RuntimeError("abort")
    assert not target.exists()
    with exclusive_run(target) as staging:
        (staging / "report.json").write_text(json.dumps({}))
    assert (target / "report.json").exists()
    with pytest.raises(FileExistsError):
        with exclusive_run(target):
            pytest.fail("overwriting a trial")


def test_untrusted_weights(tmp_path):
    (tmp_path / "config.json").write_text("{}")
    with pytest.raises((ValueError, FileNotFoundError)):
        validate_files(tmp_path)


def test_recorded_comparison_matches_held_out_labels():
    path = Path(__file__).resolve().parents[2] / "reports/sprint_36_adapter.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    train, test = cases()
    assert report["steps"] == len(train)
    assert report["labels"] == "".join(case.label for case in test)
    assert report["paired"] == compare(report["labels"], report["before"], report["after"])
    assert report["reload_matches"] and report["max_temp_c"] < 78
    assert report["min_free_ram_mib"] >= 4096 and report["min_free_vram_mib"] >= 1536
    assert report["trainable_parameters"] == 46080
    assert len(bytes.fromhex(report["weights_sha256"])) == 32
