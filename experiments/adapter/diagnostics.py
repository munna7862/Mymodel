"""Sprint 37. Deterministic family splits and paired source-selection metrics."""
import random
import re

from .pilot import Case, compare

SEED = 3701
SWAP = str.maketrans("AB", "BA")


def partitions(seed: int = SEED) -> tuple[list[Case], list[Case], list[Case]]:
    rng = random.Random(seed)
    identifiers = iter(rng.sample(range(1000, 10000), 3 * (336 + 50 + 84)))

    def build(count: int) -> list[Case]:
        rows = []
        for _ in range(count):
            subjects = [f"Port{next(identifiers)}" for _ in range(3)]
            sources = [f"{name} has {rng.randrange(20)} open stations." for name in subjects[:2]]
            rng.shuffle(subjects)
            for subject in subjects:
                question = f"How many {subject} stations are open?"
                if rng.randrange(2):
                    sources.reverse()
                for first, second in (sources, sources[::-1]):
                    label = "A" if subject in first else "B" if subject in second else "N"
                    rows.append(Case(question, first, second, label))
        return rows

    return build(336), build(50), build(84)


def labels(rows: list[Case]) -> str:
    return "".join(x.label for x in rows)


def probes() -> dict[str, list[Case]]:
    """Paired transfer checks on 30 new families, never used for selection."""
    groups: dict[str, list[Case]] = {"long_ids": [], "paraphrase": [], "wrong_property": []}
    for row in partitions(3719)[1][:180]:
        def extend(text: str) -> str:
            return re.sub(r"Port(\d+)", r"Port7\1", text)

        question, first, second = map(extend, (row.question, row.first, row.second))
        subject = question.split()[2]
        groups["long_ids"].append(Case(question, first, second, row.label))
        groups["paraphrase"].append(Case(
            f"What is the number of stations currently open at {subject}?", first, second, row.label))

        def distract(source: str) -> str:
            if subject in source:
                return source
            return f"{subject} has {source.split()[2]} employees."

        groups["wrong_property"].append(Case(question, distract(first), distract(second), row.label))
    return groups


def score(rows: list[Case], predictions: str) -> dict[str, float]:
    truth = labels(rows)
    result = compare(truth, truth, predictions)["candidate"]
    pairs = len(rows) // 2
    if len(rows) % 2 or any(truth[i].translate(SWAP) != truth[i+1] for i in range(0, len(rows), 2)):
        raise ValueError("Expected paired reversals")
    result["order_consistency"] = sum(
        predictions[i].translate(SWAP) == predictions[i+1] for i in range(0, len(rows), 2)
    ) / pairs
    result["both_orders_correct"] = sum(
        predictions[i:i+2] == truth[i:i+2] for i in range(0, len(rows), 2)
    ) / pairs
    return result


def select(validation: list[Case], predictions: list[str]) -> int:
    def rank(index: int) -> tuple[float, float]:
        metrics = score(validation, predictions[index])
        return metrics["accuracy"], metrics["both_orders_correct"]
    return max(range(len(predictions)), key=rank)
