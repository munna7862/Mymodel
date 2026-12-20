"""Release gates for the original synthetic evidence fixture; no model required."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from experiments.adapter import evidence as ev


class EvidenceTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = ev.generate()
        cls.raw = ev.payload(cls.rows)

    def test_frozen_paired_data_and_prior_exposure(self):
        self.assertEqual(ev.audit(self.raw), self.rows)
        self.assertGreater(len(ev.prior_exposure()), 1500)
        for split, rows in self.rows.items():
            self.assertEqual(len(rows), 384)
            self.assertTrue(all(r.wording == ev.WORDS[split] for r in rows))
            for row in rows:
                prompt = row.prompt()
                for hidden in (row.id, row.family, row.origin, row.slice, row.permitted_use):
                    self.assertNotIn(hidden, prompt)

    def test_rejects_wrong_origin_extra_text_leak_duplicates_and_omissions(self):
        mutations = (
            lambda x: x["test_iid"][0].update(origin="unverified"),
            lambda x: x["test_iid"][0].update(extra="private-text-not-for-output"),
            lambda x: x["test_iid"].__setitem__(0, x["train"][0]),
            lambda x: x["test_iid"].__setitem__(0, x["test_iid"][1]),
            lambda x: x["test_iid"].pop(),
        )
        for change in mutations:
            raw = deepcopy(self.raw)
            change(raw)
            with self.assertRaisesRegex(ValueError, "^Data differs from original fictional fixtures$"):
                ev.audit(raw)

    def test_whole_name_labels_conflict_and_agreement(self):
        facts = (ev.Fact("Belvoraa", "docks", 3), ev.Fact("Belvoraaz", "docks", 3))
        self.assertEqual(ev.answer(facts, "Belvoraaz", "docks"), "B")
        self.assertEqual(ev.answer(facts, "Belvoraa", "berths"), "N")
        with self.assertRaisesRegex(ValueError, "Agreeing"):
            ev.answer((facts[0], facts[0]), "Belvoraa", "docks")
        self.assertEqual(ev.answer((facts[0], ev.Fact("Belvoraa", "docks", 4)),
                                   "Belvoraa", "docks"), "N")

    def test_cross_split_containment_is_detected_before_export(self):
        from unittest.mock import patch
        with TemporaryDirectory() as temp, patch.object(ev, "prior_exposure", return_value={"belvora"}):
            destination = Path(temp) / "dataset"
            with self.assertRaisesRegex(ValueError, "Entity containment"):
                ev.export(destination)
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_cli_outputs_identical_bytes_and_refuses_to_overwrite(self):
        with TemporaryDirectory() as temp:
            result = []
            for name in ("one", "two"):
                out = Path(temp) / name
                completed = subprocess.run(
                    [sys.executable, "-m", "experiments.adapter.evidence", "export", str(out)],
                    capture_output=True, check=True,
                )
                result.append((completed.stdout, {p.name: p.read_bytes() for p in out.iterdir()}))
            self.assertEqual(result[0], result[1])
            out = Path(temp) / "one"
            with self.assertRaisesRegex(ValueError, "already exists"):
                ev.export(out)
            self.assertEqual(result[0][1], {p.name: p.read_bytes() for p in out.iterdir()})
            command = [sys.executable, "-m", "experiments.adapter.evidence", "audit", str(out)]
            subprocess.run(command, capture_output=True, check=True)
            (out / "test_ood.json").write_bytes(b"[]\n")
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)

    def test_strict_prediction_coverage(self):
        rows = self.rows["test_ood"]
        valid = [{"id": r.id, "choice": r.choice} for r in rows]
        for bad in (valid[:-1], valid + valid[0:1], valid + [{"id": "new", "choice": "A"}],
                    [{"id": valid[0]["id"], "choice": "AB"}, *valid[1:]]):
            with self.assertRaises(ValueError):
                ev.score(rows, bad)

    def test_oracle_and_shortcut_controls_per_slice(self):
        def first_matching(row, matches):
            if matches(row.a):
                return "A"
            return "B" if matches(row.b) else "N"

        def metric(rows, predictor):
            return ev.score(rows, [{"id": r.id, "choice": predictor(r)} for r in rows])

        for split, rows in self.rows.items():
            with self.subTest(split=split):
                oracle = metric(rows, lambda r: r.choice)
                for group in oracle.values():
                    self.assertEqual((group["accuracy"], group["both_orders"],
                                      group["complete_groups"], group["families"]),
                                     (1, 1, 1, ev.FAMILIES))
                    self.assertEqual(group["family_bootstrap_95"], [1, 1])
                for predictor in (lambda r: "A", lambda r: "B", lambda r: "N",
                                  lambda r: "A" if r.a.value <= r.b.value else "B"):
                    shortcut = metric(rows, predictor)
                    for answerable in ev.SLICES[:2]:
                        self.assertLessEqual(shortcut[answerable]["accuracy"], .5)
                        self.assertEqual(shortcut[answerable]["complete_groups"], 0)
                entity = metric(rows, lambda r: first_matching(r, lambda f: f.entity == r.entity))
                prop = metric(rows, lambda r: first_matching(r, lambda f: f.property == r.property))
                for result, key in ((entity, "property_switch"), (prop, "prefix_distractor")):
                    self.assertEqual(result[key]["accuracy"], .5)
                    self.assertEqual(result[key]["complete_groups"], 0)
                for key in ev.SLICES[2:]:
                    self.assertEqual(metric(rows, lambda r: "A")[key]["accuracy"], 0)
                    self.assertEqual(metric(rows, lambda r: "N")[key]["accuracy"], 1)
