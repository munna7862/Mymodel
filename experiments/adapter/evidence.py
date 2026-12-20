"""NOVA Sprint 38: synthetic evidence data, immutable export and paired audit."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import random
import re
from tempfile import TemporaryDirectory
from unicodedata import normalize

from .diagnostics import partitions, probes
from .pilot import cases

VERSION = 1
FAMILIES = 32
SPLITS = ("train", "validation", "test_iid", "test_ood")
SLICES = ("property_switch", "prefix_distractor", "conflict", "missing")
PROPERTIES = ("docks", "cranes", "sheds", "berths")
POOLS = dict(zip(SPLITS, ("Belvora", "Cynthel", "Druvane", "Fexori")))
WORDS = {"train": 0, "validation": 1, "test_iid": 0, "test_ood": 2}
ORIGIN = "original fictional fixtures"
PERMITTED_USE = "NOVA training and benchmarking"
PINNED_TESTS: dict[str, str] = {'test_iid': '41e1b2657972d04e13c410ac4a16a32ae75d6d9e0400b1e0664ae9528bca4d19', 'test_ood': 'ddd488d3bc21250dde574c2dd79d693c5805954a66c76caa81dca3cff7cfeb99'}


def canonical(value: object) -> bytes:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                     separators=(",", ":"))
    return (normalize("NFC", raw) + "\n").encode("utf-8")


def digest(value: object) -> str:
    return sha256(canonical(value)).hexdigest()


@dataclass(frozen=True)
class Fact:
    entity: str
    property: str
    value: int


@dataclass(frozen=True)
class Row:
    id: str
    family: str
    split: str
    slice: str
    wording: int
    entity: str
    property: str
    a: Fact
    b: Fact
    choice: str
    origin: str = ORIGIN
    permitted_use: str = PERMITTED_USE

    def prompt(self) -> str:
        if self.wording == 0:
            question = f"How many {self.property} does {self.entity} have?"
        elif self.wording == 1:
            question = f"Give the count of {self.property} recorded for {self.entity}."
        else:
            question = f"For {self.entity}, which report gives the tally of {self.property}?"

        def source(f: Fact) -> str:
            return (f"{f.entity} has {f.value} {f.property}.",
                    f"The record lists {f.value} {f.property} at {f.entity}.",
                    f"An inventory for {f.entity} counts {f.value} {f.property}.")[self.wording]

        return ("Which source answers the question? Choose A, B, or N for neither. "
                "If both sources contradict each other about the requested fact, choose N.\n"
                f"{question}\nA: {source(self.a)}\nB: {source(self.b)}\nAnswer:")


def answer(facts: tuple[Fact, Fact], entity: str, prop: str) -> str:
    matching = [index for index, f in enumerate(facts)
                if (f.entity.casefold(), f.property) == (entity.casefold(), prop)]
    if len(matching) == 2 and facts[0].value == facts[1].value:
        raise ValueError("Agreeing sources are outside the benchmark")
    return "AB"[matching[0]] if len(matching) == 1 else "N"


def generate() -> dict[str, list[Row]]:
    output: dict[str, list[Row]] = {}
    for split in SPLITS:
        rows: list[Row] = []
        for kind_idx, kind in enumerate(SLICES):
            for i in range(FAMILIES):
                index = kind_idx * FAMILIES + i
                entity = POOLS[split] + chr(97 + index // 26) + chr(97 + index % 26)
                near = entity + "z"
                p, q, missing = (PROPERTIES[(i + offset) % len(PROPERTIES)]
                                 for offset in (0, 1, 2))
                v = 3 + (i // 4) % 4
                w = 3 + (i // 4 + 1 + (i % 2)) % 4
                second = v if (i // 16) % 2 == 0 else w
                if kind == "property_switch":
                    a, b = Fact(entity, p, v), Fact(entity, q, second)
                    requests = ((entity, p, "A"), (entity, q, "B"))
                elif kind == "prefix_distractor":
                    a, b = Fact(entity, p, v), Fact(near, p, second)
                    requests = ((entity, p, "A"), (near, p, "B"))
                elif kind == "conflict":
                    a, b = Fact(entity, p, v), Fact(entity, p, w)
                    requests = ((entity, p, "N"),)
                else:
                    a, b = Fact(entity, p, v), Fact(entity, q, second)
                    requests = ((entity, missing, "N"),)
                family = digest([VERSION, split, kind, entity])[:24]
                for name, requested, intended in requests:
                    for reverse in (False, True):
                        first, last = (b, a) if reverse else (a, b)
                        choice = intended.translate(str.maketrans("AB", "BA")) if reverse else intended
                        row_id = digest([VERSION, family, name, requested, asdict(first), asdict(last)])[:24]
                        rows.append(Row(row_id, family, split, kind, WORDS[split],
                                        name, requested, first, last, choice))
        output[split] = sorted(rows, key=lambda row: row.id)
    return output


def prior_exposure() -> set[str]:
    """Reconstruct all earlier released fixture families, including both probe seeds."""
    old = [*cases(), *partitions(3701), *partitions(3719), *probes().values()]
    return {word.casefold() for group in old for row in group
            for text in (row.question, row.first, row.second)
            for word in re.findall(r"\bPort\d+\b", text)}


def audit(raw: dict) -> dict[str, list[Row]]:
    """No caller-controlled text is accepted or emitted in diagnostics."""
    if type(raw) is not dict or set(raw) != set(SPLITS):
        raise ValueError("Unexpected split set")
    expected = generate()
    seen: dict[str, set[str]] = {"exposure": prior_exposure()}
    ids: set[str] = set()
    all_families: set[str] = set()
    for split in SPLITS:
        rows = expected[split]
        payload = [asdict(row) for row in rows]
        if type(raw[split]) is not list or len(raw[split]) != len(rows) or any(
            canonical(supplied) != canonical(wanted)
            for supplied, wanted in zip(raw[split], payload, strict=True)
        ):
            raise ValueError("Data differs from original fictional fixtures")
        if split.startswith("test_") and digest(payload) != PINNED_TESTS.get(split):
            raise ValueError("Frozen test digest mismatch")

        groups: dict[tuple[str, str], list[Row]] = defaultdict(list)
        names: set[str] = set()
        for row in rows:
            if row.id in ids:
                raise ValueError("Duplicate row")
            ids.add(row.id)
            names.update(e.casefold() for e in (row.entity, row.a.entity, row.b.entity))
            if answer((row.a, row.b), row.entity, row.property) != row.choice:
                raise ValueError("Fixture label disagrees with evidence")
            groups[(row.slice, row.family)].append(row)

        if any(a in b or b in a for names_before in seen.values()
               for a in names for b in names_before):
            raise ValueError("Entity containment crosses partitions or prior exposure")
        seen[split] = names
        for kind in SLICES:
            families = [g for (actual, _), g in groups.items() if actual == kind]
            answerable = kind in SLICES[:2]
            if len(families) != FAMILIES:
                raise ValueError("Missing independent families")
            want_choices = Counter({"A": 2, "B": 2} if answerable else {"N": 2})
            property_counts: Counter[str] = Counter()
            value_counts: Counter[int] = Counter()
            for family in families:
                if family[0].family in all_families or Counter(r.choice for r in family) != want_choices:
                    raise ValueError("Reused family or unbalanced labels")
                all_families.add(family[0].family)
                property_counts.update(r.property for r in family)
                value_counts.update(f.value for r in family for f in (r.a, r.b))
                by_question: dict[tuple[str, str], list[Row]] = defaultdict(list)
                for row in family:
                    by_question[(row.entity, row.property)].append(row)
                if len(by_question) != (2 if answerable else 1) or any(
                    len(pair) != 2 or (pair[0].a, pair[0].b) != (pair[1].b, pair[1].a)
                    for pair in by_question.values()
                ):
                    raise ValueError("Incomplete order or question switch")
            if set(property_counts) != set(PROPERTIES) or len(set(property_counts.values())) != 1:
                raise ValueError("Unbalanced requested properties")
            if set(value_counts) != set(range(3, 7)) or len(set(value_counts.values())) != 1:
                raise ValueError("Unbalanced source values")
    return expected


def score(rows: list[Row], predictions: list[dict]) -> dict[str, dict]:
    if not rows or len({r.split for r in rows}) != 1:
        raise ValueError("Score one nonempty partition at a time")
    choices: dict[str, str] = {}
    for item in predictions:
        if (type(item) is not dict or set(item) != {"id", "choice"}
                or type(item["id"]) is not str or type(item["choice"]) is not str
                or item["choice"] not in ("A", "B", "N") or item["id"] in choices):
            raise ValueError("Invalid or duplicate prediction")
        choices[item["id"]] = item["choice"]
    if choices.keys() != {r.id for r in rows} or len(choices) != len(rows):
        raise ValueError("Prediction IDs must cover exactly the scored split")
    result = {}
    for kind in SLICES:
        members = [r for r in rows if r.slice == kind]
        groups: dict[str, list[bool]] = defaultdict(list)
        pairs: dict[tuple[str, str, str], list[bool]] = defaultdict(list)
        for row in members:
            correct = choices[row.id] == row.choice
            groups[row.family].append(correct)
            pairs[(row.family, row.entity, row.property)].append(correct)
        scores = [all(groups[key]) for key in sorted(groups)]
        if not scores:
            raise ValueError("Missing slice")
        # Resample independent families rather than treating paired prompts as independent.
        rng = random.Random(3801)
        draws = sorted(sum(rng.choices(scores, k=len(scores))) / len(scores) for _ in range(1000))
        result[kind] = {
            "prompts": len(members), "accuracy": sum(map(sum, groups.values())) / len(members),
            "both_orders": sum(map(all, pairs.values())) / len(pairs),
            "families": len(scores), "complete_groups": sum(scores) / len(scores),
            "family_bootstrap_95": [draws[24], draws[975]],
            "choice_counts": dict(Counter(choices[r.id] for r in members)),
        }
    return result


def payload(rows: dict[str, list[Row]]) -> dict[str, list[dict]]:
    return {split: [asdict(row) for row in group] for split, group in rows.items()}


def export(destination: Path) -> dict:
    raw = payload(generate())
    audit(raw)  # validate everything before creating even the staging directory
    if destination.exists() or destination.is_symlink():
        raise ValueError("Destination already exists")
    manifest = {"version": VERSION, "splits": {
        split: {"count": len(raw[split]), "sha256": digest(raw[split])} for split in SPLITS}}
    with TemporaryDirectory(prefix=".nova-s38-", dir=destination.parent) as name:
        staged = Path(name) / "dataset"
        staged.mkdir()
        for split in SPLITS:
            (staged / f"{split}.json").write_bytes(canonical(raw[split]))
        (staged / "manifest.json").write_bytes(canonical(manifest))
        staged.rename(destination)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    output = sub.add_parser("export")
    output.add_argument("output", type=Path)
    verify = sub.add_parser("audit")
    verify.add_argument("dataset", type=Path)
    args = parser.parse_args()
    if args.command == "export":
        print(canonical(export(args.output)).decode(), end="")
    else:
        expected = payload(generate())
        for split, rows in expected.items():
            if (args.dataset / f"{split}.json").read_bytes() != canonical(rows):
                raise ValueError("Split bytes do not match the frozen export")
        audit(expected)
        manifest = {"version": VERSION, "splits": {
            split: {"count": len(expected[split]), "sha256": digest(expected[split])} for split in SPLITS}}
        if (args.dataset / "manifest.json").read_bytes() != canonical(manifest):
            raise ValueError("Manifest does not match the split files")
        print("Evidence dataset audit passed.")


if __name__ == "__main__":
    main()
