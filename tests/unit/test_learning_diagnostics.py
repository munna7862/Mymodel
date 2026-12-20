from collections import Counter
import re

import pytest

from experiments.adapter.diagnostics import partitions, score, select
from experiments.adapter.pilot import cases


def names(rows):
    return set(re.findall(r"Port\d+", " ".join(x.prompt() for x in rows)))


def test_balanced_counterfactuals():
    seen = names(sum(cases(), []))
    for rows, size in zip(partitions(), [2016, 300, 504], strict=True):
        assert len(rows) == size
        assert not seen & names(rows)
        seen.update(names(rows))
        assert len(names(rows)) == size // 2
        assert len({x.prompt() for x in rows}) == size
        for i in range(0, size, 6):
            group = rows[i:i+6]
            assert len(names(group)) == 3
            assert Counter(x.label for x in group) == dict.fromkeys("ABN", 2)
            for x, y in zip(group[::2], group[1::2]):
                assert x.question == y.question
                assert (x.first, x.second) == (y.second, y.first)
                for row in (x, y):
                    subject = row.question.split()[2]
                    assert row.label == ("A" if subject in row.first else "B" if subject in row.second else "N")


def test_order_score_and_selection():
    rows = partitions()[1]
    correct = "".join(x.label for x in rows)
    biased = "A" * len(rows)
    assert score(rows, biased)["accuracy"] == 1 / 3
    assert score(rows, biased)["both_orders_correct"] == 0
    assert score(rows, correct)["both_orders_correct"] == 1
    assert score(rows, correct)["order_consistency"] == 1
    assert score(rows, "N" * len(rows))["order_consistency"] == 1
    assert score(rows, "N" * len(rows))["source_accuracy"] == 0
    assert select(rows, [biased, correct]) == 1
    assert select(rows, [correct, correct]) == 0
    for bad in ("", correct[:-1], biased + "A", "X" * len(rows)):
        with pytest.raises(ValueError):
            score(rows, bad)


def test_recorded_learning_results():
    import json
    from pathlib import Path

    from experiments.adapter.diagnostics import labels
    from experiments.adapter.pilot import compare

    reports = Path(__file__).resolve().parents[2] / "reports"
    result = json.loads((reports / "sprint_37_learning.json").read_text(encoding="utf-8"))
    previous = json.loads((reports / "sprint_36_adapter.json").read_text(encoding="utf-8"))
    assert result["replay"]["base"]["predictions"] == previous["before"]
    assert result["replay"]["adapter"]["predictions"] == previous["after"]
    assert len(set(result["tokens"])) == 3
    train, validation, test = partitions()
    tiny = result["memorization"]
    assert tiny["metrics"] == score(train[:18], tiny["predictions"])
    assert tiny["metrics"]["accuracy"] >= .95
    trials = result["trials"]
    assert [t["depth"] for t in trials] == [12, 30]
    for trial in trials:
        assert trial["metrics"] == score(validation, trial["predictions"])
        assert trial["steps"] == len(train) // 6
        assert trial["max_grad_norm"] > 0 and trial["min_update_norm"] > 0
    selected = select(validation, [t["predictions"] for t in trials])
    assert result["selected"] == trials[selected]["name"]
    assert result["reload_matches"] and result["labels"] == labels(test)
    before, after = (result[key]["predictions"] for key in ("baseline", "candidate"))
    assert result["paired"] == compare(labels(test), before, after)
    assert result["baseline"]["metrics"] == score(test, before)
    assert result["candidate"]["metrics"] == score(test, after)
    assert score(test, after)["accuracy"] > max(1/3, score(test, before)["accuracy"])
    assert result["max_temp_c"] < 78
    assert result["min_free_vram_mib"] >= 1536 and result["min_free_ram_mib"] >= 4096


def test_frozen_transfer_probes():
    import json
    from pathlib import Path

    from experiments.adapter.diagnostics import probes

    reports = Path(__file__).resolve().parents[2] / "reports"
    primary = json.loads((reports / "sprint_37_learning.json").read_text(encoding="utf-8"))
    report = json.loads((reports / "sprint_37_transfer.json").read_text(encoding="utf-8"))
    assert primary["weights_sha256"] == report["weights_sha256"]
    groups = probes()
    assert len(groups) == 3 and names(groups["long_ids"]).isdisjoint(names(sum(partitions(), [])))
    for key, rows in groups.items():
        assert len(rows) == len({x.prompt() for x in rows}) == 180
        assert names(rows) == names(groups["long_ids"])
        for row in rows:
            subject, = re.findall(r"Port\d+", row.question)
            correct = [c for c, source in zip("AB", [row.first, row.second])
                       if subject in source and "open stations" in source]
            assert correct == ([] if row.label == "N" else [row.label])
        item = report["tests"][key]
        assert score(rows, item["before"]) == item["base"]
        assert score(rows, item["after"]) == item["adapter"]
