"""Cloud/CI lane: exercise the trainer protocol without CUDA or model weights."""
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from experiments.adapter import evidence, train39 as run


@dataclass
class FixtureBackend:
    mismatch: bool = False
    failed_memo: bool = False
    modeled_orders: list = field(default_factory=list)

    def fit(self, config, batches, validation, adapter, *, memorize):
        assert all(row.split == "train" for batch in batches for row in batch)
        assert all(row.split == ("train" if memorize else "validation") for row in validation)
        if not memorize:
            self.modeled_orders.append([[row.id for row in batch] for batch in batches])
        predictions = [{"id": r.id, "choice": ("A" if self.failed_memo else r.choice)}
                       for r in validation]
        if adapter is not None:
            adapter.mkdir()
            (adapter / run.FILES[0]).write_bytes(b'{"fixture":true}')
            (adapter / run.FILES[1]).write_bytes(config.name.encode())
        return run.Trial(config.name, config.layers * 4, len(batches), 1., .2, .5, .1, predictions)

    def predict_saved(self, adapter, validation):
        assert run.adapter_digest(adapter)
        return [{"id": r.id, "choice": ("N" if self.mismatch else r.choice)} for r in validation]

    def details(self):
        return {"backend": "fixture", "real_training": False}


class Train39Test(TestCase):
    def test_exact_budget_selection_and_artifact_from_fixtures(self):
        with TemporaryDirectory() as root:
            target = Path(root) / "run"
            backend = FixtureBackend()
            report = run.run(target, backend)
            self.assertEqual(backend.modeled_orders[0], backend.modeled_orders[1])
            self.assertEqual(report["training_order_sha256"], evidence.digest(backend.modeled_orders[0]))
            self.assertEqual(report["selection_reason"], "fewer_parameters")
            self.assertEqual(report["selected"], "upper")
            self.assertTrue(report["reload_matches"])
            self.assertEqual(report["adapter_sha256"], run.adapter_digest(target / "adapter"))
            self.assertEqual({p.name for p in target.iterdir()}, {"adapter", "report.json"})
            self.assertEqual({p.name for p in (target / "adapter").iterdir()}, set(run.FILES))
            self.assertTrue(report["experiment_only"])
            self.assertNotIn("test_", (target / "report.json").read_text())
            original = (target / "report.json").read_bytes()
            with self.assertRaises(FileExistsError):
                run.run(target, FixtureBackend())
            self.assertEqual((target / "report.json").read_bytes(), original)

    def test_refuses_no_learning_and_reload_mismatch_without_partial_output(self):
        for backend, message in ((FixtureBackend(failed_memo=True), "Memorization"),
                                 (FixtureBackend(mismatch=True), "Reload")):
            with self.subTest(message=message), TemporaryDirectory() as root:
                target = Path(root) / "run"
                with self.assertRaisesRegex(ValueError, message):
                    run.run(target, backend)
                self.assertFalse(target.exists())

    def test_no_held_out_references_generation_or_rows(self):
        from unittest.mock import patch
        trainer = Path(run.__file__)
        for source in (trainer, trainer.with_name("train39_cuda.py")):
            text = source.read_text(encoding="utf-8")
            for forbidden in ("test_iid", "test_ood", "PINNED_TESTS"):
                self.assertNotIn(forbidden, text)
        with self.assertRaisesRegex(ValueError, "only"):
            run.use_split(evidence.generate_partition("test_ood"), "train")
        seen = []

        def partition(split):
            seen.append(split)
            return evidence.generate_partition(split)

        with TemporaryDirectory() as root, patch.object(run, "generate_partition", side_effect=partition):
            run.run(Path(root) / "test-run", FixtureBackend())
        self.assertEqual(seen, ["train", "validation"])

    def test_finds_context_dependent_encoding_in_nongold_answer(self):
        row = evidence.generate_partition("train")[0]

        class Tokenizer:
            def encode(self, text, **kwargs):
                ids = {c: i + 12 for i, c in enumerate(run.CHOICES)}
                if text.strip() in ids:
                    return [ids[text.strip()]]
                if text == row.prompt():
                    return [1, 2]
                if text[-1] == ("N" if row.choice != "N" else "A"):
                    return [1, 7, ids[text[-1]]]
                return [1, 2, ids[text[-1]]]

        with self.assertRaisesRegex(ValueError, "boundary"):
            run.choices_in_context(Tokenizer(), [row])

    def test_lexicographic_selection_and_nonfinite_evidence(self):
        a = run.Trial("a", 10, 2, 1., .3, .2, .1, [])
        b = run.Trial("b", 8, 2, 1., .3, .2, .1, [])
        self.assertEqual(run.choose([(a, dict(families_correct=2, prompts_correct=2)),
                                     (b, dict(families_correct=1, prompts_correct=8))]),
                         ("a", "validation_complete_families"))
        b.last_loss = float("nan")
        with self.assertRaisesRegex(ValueError, "finite"):
            run.metrics([], b)

    def test_digest_contract_with_runtime_registry(self):
        try:
            from nova.training.model_registry import artifact_sha256
        except ModuleNotFoundError as error:
            if error.name != "nova":
                raise
            self.skipTest("Offline isolated source tree does not install NOVA")
        with TemporaryDirectory() as root:
            target = Path(root)
            for filename in run.FILES:
                (target / filename).write_bytes(filename.encode())
            self.assertEqual(run.adapter_digest(target), artifact_sha256(target))
            (target / "README.md").write_text("not part of the adapter", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "exactly"):
                run.adapter_digest(target)
