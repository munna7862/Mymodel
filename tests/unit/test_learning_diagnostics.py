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
