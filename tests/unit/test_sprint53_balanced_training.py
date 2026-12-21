"""Offline CPU unit tests for Sprint 53 balanced 3B QLoRA training and regression gates."""
from __future__ import annotations

from collections import Counter
import contextlib
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments.adapter import evaluate, nf4, train40, train53, train53_cuda
from experiments.adapter.evidence import SLICES, generate_partition


def _make_validation(slice_acc: dict[str, float], choices: dict[str, int], both_orders: float) -> dict:
    by_slice = {
        kind: {
            "prompts": 128 if kind in ("property_switch", "prefix_distractor") else 64,
            "accuracy": slice_acc[kind],
            "both_orders": both_orders,
            "families": 32,
            "complete_groups": slice_acc[kind],
            "family_bootstrap_95": [slice_acc[kind], slice_acc[kind]],
            "choice_counts": {},
        }
        for kind in SLICES
    }
    prompts = sum(choices.values())
    correct = sum(round(by_slice[k]["accuracy"] * by_slice[k]["prompts"]) for k in SLICES)
    ab_total = choices["A"] + choices["B"]
    return {
        "overall": {
            "prompts": prompts,
            "prompts_correct": correct,
            "accuracy": correct / prompts,
            "families": 128,
            "families_correct": round(sum(by_slice[k]["complete_groups"] * 32 for k in SLICES)),
            "complete_groups": sum(by_slice[k]["complete_groups"] * 32 for k in SLICES) / 128,
            "both_orders": both_orders,
            "min_slice_accuracy": min(slice_acc.values()),
            "choice_counts": dict(choices),
            "ab_skew": abs(choices["A"] - choices["B"]) / max(1, ab_total),
            "max_choice_share": max(choices.values()) / prompts,
        },
        "by_slice": by_slice,
    }


def _fake_report(label: str, steps: int, lr: float, baseline: dict, candidate: dict,
                 snapshot: dict | None = None, loss_last: float = 0.2) -> dict:
    snap = snapshot or {
        "model_id": "Qwen/Qwen2.5-3B-Instruct",
        "revision": "a" * 40,
        "files": {"config.json": {"size": 10, "sha256": "0" * 64}},
    }
    return {
        "status": "completed",
        "run_label": label,
        "snapshot": snap,
        "steps": steps,
        "learning_rate": lr,
        "seed": 5301,
        "adapter_sha256": "b" * 64,
        "peak_cuda_reserved_mib": 3400,
        "baseline_validation": baseline,
        "validation": candidate,
        "learning_curve": [
            {"step": 1, "loss": 1.2, "skipped": False},
            {"step": steps, "loss": loss_last, "skipped": False},
        ],
    }


class Sprint53BalancedTrainingTest(unittest.TestCase):
    def setUp(self):
        self.train_rows = generate_partition("train")
        self.valid_rows = generate_partition("validation")
        self.baseline = _make_validation(
            {"property_switch": 0.0234, "prefix_distractor": 0.0313, "conflict": 1.0, "missing": 1.0},
            {"A": 5, "B": 7, "N": 372},
            both_orders=0.35,
        )

    def test_balanced_schedule_exact_ratios_and_determinism(self):
        for steps in train53.ALLOWED_STEPS:
            with self.subTest(steps=steps):
                sched_a = train53.balanced_family_schedule(self.train_rows, steps=steps, seed=5301)
                sched_b = train53.balanced_family_schedule(self.train_rows, steps=steps, seed=5301)
                info = train53.schedule_summary(sched_a)
                self.assertEqual(sched_a, sched_b)
                self.assertEqual(info["steps"], steps)
                self.assertTrue(info["all_families_paired"])
                self.assertEqual(set(info["slice_steps"].values()), {steps // 4})
                self.assertEqual(len(set(info["choice_counts"].values())), 1)

    def test_paired_source_orders_and_cycle_variety(self):
        sched = train53.balanced_family_schedule(self.train_rows, steps=48, seed=101)
        for cycle_start in range(0, len(sched), 4):
            cycle = sched[cycle_start:cycle_start + 4]
            self.assertEqual({batch[0].slice for batch in cycle}, set(SLICES))
        for batch in sched:
            self.assertGreaterEqual(len(batch), 2)
            counts = Counter(row.choice for row in batch)
            if batch[0].slice in ("property_switch", "prefix_distractor"):
                self.assertEqual(counts["A"], counts["B"])
                self.assertEqual(counts["N"], 0)
            else:
                self.assertEqual(counts["N"], len(batch))
        other = train53.balanced_family_schedule(self.train_rows, steps=48, seed=202)
        self.assertNotEqual(
            train53.schedule_summary(sched)["schedule_sha256"],
            train53.schedule_summary(other)["schedule_sha256"],
        )

    def test_strict_split_isolation(self):
        for split in ("validation", "test_iid", "test_ood"):
            with self.subTest(split=split), self.assertRaises(ValueError):
                train53.balanced_family_schedule(generate_partition(split), steps=24)
        with self.assertRaises(ValueError):
            train53.stratified_validation_subset(self.train_rows)

    def test_hyperparameter_validation_and_lr_schedule(self):
        for bad_steps in (12, 30, 50, 132, True):
            with self.subTest(steps=bad_steps), self.assertRaisesRegex(train40.Refused, "invalid_steps"):
                train53.validate_hyperparameters(bad_steps, 1e-4)
        for bad_lr in (1e-6, 1e-3, 0.0, float("nan"), float("inf"), True):
            with self.subTest(lr=bad_lr), self.assertRaisesRegex(train40.Refused, "invalid_learning_rate"):
                train53.validate_hyperparameters(48, bad_lr)

        mults = [train53.lr_multiplier(step, 48) for step in range(48)]
        self.assertAlmostEqual(mults[0], 0.1)
        self.assertAlmostEqual(mults[max(2, 48 // 10)], 1.0)
        self.assertAlmostEqual(mults[-1], 0.1)
        self.assertTrue(all(0.1 <= m <= 1.0 and math.isfinite(m) for m in mults))

    def test_stratified_validation_subset_and_completeness_check(self):
        subset = train53.stratified_validation_subset(self.valid_rows)
        self.assertEqual(len(subset), 32)
        self.assertEqual(Counter(row.slice for row in subset), {k: 8 for k in SLICES})

        partial_preds = [{"id": r.id, "choice": r.choice} for r in self.valid_rows[:12]]
        with self.assertRaisesRegex(train40.Refused, "incomplete_validation_split"):
            train53.evaluate_validation(self.valid_rows[:12], partial_preds)

        full_preds = [{"id": r.id, "choice": r.choice} for r in self.valid_rows]
        result = train53.evaluate_validation(self.valid_rows, full_preds)
        self.assertEqual(result["overall"]["prompts"], 384)
        self.assertEqual(result["overall"]["accuracy"], 1.0)
        self.assertEqual(result["overall"]["complete_groups"], 1.0)
        self.assertEqual(result["overall"]["choice_counts"], {"A": 128, "B": 128, "N": 128})
        self.assertEqual(result["overall"]["ab_skew"], 0.0)

    def test_regression_gate_rejects_12step_failure_and_accepts_balanced_candidate(self):
        failure_12step = _make_validation(
            {"property_switch": 0.5234, "prefix_distractor": 0.0469, "conflict": 0.9844, "missing": 0.0625},
            {"A": 156, "B": 25, "N": 203},
            both_orders=0.30,
        )
        gate_fail = train53.check_regression_gate(self.baseline, failure_12step)
        self.assertFalse(gate_fail["passed"])
        joined = " ".join(gate_fail["failures"])
        self.assertIn("overall_gain", joined)
        self.assertIn("slice_drop:missing", joined)
        self.assertIn("slice_floor:prefix_distractor", joined)
        self.assertIn("ab_skew", joined)
        self.assertIn("both_orders", joined)

        n_collapse = _make_validation(
            {"property_switch": 0.0, "prefix_distractor": 0.0, "conflict": 1.0, "missing": 1.0},
            {"A": 0, "B": 0, "N": 384},
            both_orders=0.33,
        )
        gate_n = train53.check_regression_gate(self.baseline, n_collapse)
        self.assertFalse(gate_n["passed"])
        self.assertIn("max_choice_share", " ".join(gate_n["failures"]))

        strong = _make_validation(
            {"property_switch": 0.92, "prefix_distractor": 0.88, "conflict": 0.95, "missing": 0.96},
            {"A": 126, "B": 129, "N": 129},
            both_orders=0.90,
        )
        gate_pass = train53.check_regression_gate(self.baseline, strong)
        self.assertTrue(gate_pass["passed"])
        self.assertEqual(gate_pass["failures"], [])

    def test_compare_candidates_ranking_mismatch_and_markdown(self):
        weak = _make_validation(
            {"property_switch": 0.55, "prefix_distractor": 0.10, "conflict": 0.95, "missing": 0.10},
            {"A": 160, "B": 20, "N": 204},
            both_orders=0.35,
        )
        good = _make_validation(
            {"property_switch": 0.85, "prefix_distractor": 0.80, "conflict": 0.94, "missing": 0.94},
            {"A": 124, "B": 128, "N": 132},
            both_orders=0.82,
        )
        best = _make_validation(
            {"property_switch": 0.94, "prefix_distractor": 0.91, "conflict": 0.97, "missing": 0.97},
            {"A": 128, "B": 128, "N": 128},
            both_orders=0.92,
        )
        comp = train53.compare_candidates([
            _fake_report("weak-24", 24, 1e-4, self.baseline, weak),
            _fake_report("good-48", 48, 1e-4, self.baseline, good),
            _fake_report("best-96", 96, 5e-5, self.baseline, best),
        ])
        self.assertEqual(comp["recommended_candidate"], "best-96")
        self.assertFalse(comp["promotion_allowed"])
        self.assertFalse(comp["heldout_used"])
        self.assertEqual([c["run_label"] for c in comp["candidates"]], ["best-96", "good-48", "weak-24"])

        all_fail = train53.compare_candidates([_fake_report("weak-24", 24, 1e-4, self.baseline, weak)])
        self.assertIsNone(all_fail["recommended_candidate"])

        with self.assertRaisesRegex(train40.Refused, "snapshot_identity_mismatch"):
            train53.compare_candidates([
                _fake_report("a", 24, 1e-4, self.baseline, good),
                _fake_report("b", 48, 1e-4, self.baseline, best, snapshot={
                    "model_id": "Qwen/Qwen2.5-3B-Instruct",
                    "revision": "c" * 40,
                    "files": {},
                }),
            ])

        md = train53.render_comparison_markdown(comp)
        self.assertIn("# Sprint 53 Validation Comparison", md)
        self.assertIn("## Candidate Ranking", md)
        self.assertIn("## Per-Slice Validation Accuracy", md)
        self.assertIn("## Prediction Bias (A / B / N Counts)", md)
        self.assertNotIn(str(Path.home()), md)

    def test_cli_plan_compare_and_no_gpu_run_refusal(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = train53.main(["plan", "--steps", "48", "--lr", "1e-4", "--seed", "5301"])
        self.assertEqual(code, 0)
        plan = json.loads(buf.getvalue())
        self.assertEqual(plan["status"], "planned")
        self.assertEqual(plan["choice_counts"], {"A": 48, "B": 48, "N": 48})
        self.assertFalse(plan["heldout_used"])
        self.assertFalse(plan["promotion_allowed"])

        good = _make_validation(
            {"property_switch": 0.90, "prefix_distractor": 0.85, "conflict": 0.95, "missing": 0.95},
            {"A": 127, "B": 128, "N": 129},
            both_orders=0.88,
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rep_path = root / "r1.json"
            rep_path.write_text(json.dumps(_fake_report("r1", 48, 1e-4, self.baseline, good)), encoding="utf-8")
            md_path = root / "summary.md"

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(train53.main(["compare", "--reports", str(rep_path), "--out-md", str(md_path)]), 0)
            self.assertTrue(md_path.is_file())

            # No-clobber: existing --out-md is refused.
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(train53.main(["compare", "--reports", str(rep_path), "--out-md", str(md_path)]), 2)
            self.assertEqual(json.loads(buf.getvalue())["reason"], "output_already_exists")

            # Run refuses cleanly when GPU unavailable without creating output.
            snap = root / "snap"
            snap.mkdir()
            files = {
                "config.json": json.dumps({
                    "model_type": "qwen2", "architectures": ["Qwen2ForCausalLM"],
                    "hidden_size": 2048, "num_hidden_layers": 36, "intermediate_size": 11008,
                    "num_attention_heads": 16, "num_key_value_heads": 2,
                    "vocab_size": 151936, "tie_word_embeddings": True,
                }).encode(),
                "tokenizer_config.json": b'{"tokenizer_class": "Qwen2Tokenizer"}',
                "tokenizer.json": b"{}",
                "model.safetensors": b"fixture",
            }
            manifest_files = {}
            from hashlib import sha256
            for name, blob in files.items():
                (snap / name).write_bytes(blob)
                manifest_files[name] = {"size": len(blob), "sha256": sha256(blob).hexdigest()}
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({
                "model_id": "Qwen/Qwen2.5-3B-Instruct",
                "revision": "a" * 40,
                "files": manifest_files,
            }), encoding="utf-8")
            out_dir = root / "out"
            buf = io.StringIO()
            with patch.object(train53_cuda, "_gpu", side_effect=train40.Refused("nvidia_telemetry_unavailable")), \
                 contextlib.redirect_stdout(buf):
                code = train53.main([
                    "run", "--snapshot", str(snap), "--manifest", str(manifest),
                    "--model-id", "Qwen/Qwen2.5-3B-Instruct", "--revision", "a" * 40,
                    "--output", str(out_dir), "--steps", "24", "--lr", "1e-4",
                ])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(buf.getvalue())["reason"], "nvidia_telemetry_unavailable")
            self.assertFalse(out_dir.exists())

    def test_load_baseline_validation_checks_snapshot_quantization_and_shape(self):
        snap = {
            "model_id": "Qwen/Qwen2.5-3B-Instruct",
            "revision": "a" * 40,
            "files": {"config.json": {"size": 10, "sha256": "0" * 64}},
        }
        valid_payload = _fake_report("base", 24, 1e-4, self.baseline, self.baseline, snapshot=snap)
        valid_payload["quantization"] = "nf4_double_fp16"

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"

            # Valid NF4 report with baseline_validation succeeds.
            path.write_text(json.dumps(valid_payload), encoding="utf-8")
            loaded = train53_cuda._load_baseline_validation(path, snap)
            self.assertEqual(loaded["overall"]["prompts"], 384)

            # Valid NF4 report falling back to validation succeeds.
            fallback_payload = dict(valid_payload)
            fallback_payload.pop("baseline_validation")
            path.write_text(json.dumps(fallback_payload), encoding="utf-8")
            loaded_fb = train53_cuda._load_baseline_validation(path, snap)
            self.assertEqual(loaded_fb["overall"]["prompts"], 384)

            # Snapshot mismatch refused.
            wrong_snap = dict(snap, revision="b" * 40)
            with self.assertRaisesRegex(train40.Refused, "baseline_snapshot_mismatch"):
                train53_cuda._load_baseline_validation(path, wrong_snap)

            # Missing or mismatched quantization refused.
            for bad_quant in (None, "fp16", "int8"):
                with self.subTest(quantization=bad_quant):
                    bad = dict(valid_payload)
                    if bad_quant is None:
                        bad.pop("quantization")
                    else:
                        bad["quantization"] = bad_quant
                    path.write_text(json.dumps(bad), encoding="utf-8")
                    with self.assertRaisesRegex(train40.Refused, "baseline_quantization_mismatch"):
                        train53_cuda._load_baseline_validation(path, snap)

            # Explicit empty/null baseline_validation must NOT fall back to validation.
            for bad_bl in ({}, None, [], ""):
                with self.subTest(explicit_baseline=bad_bl):
                    bad_explicit = dict(valid_payload)
                    bad_explicit["baseline_validation"] = bad_bl
                    path.write_text(json.dumps(bad_explicit), encoding="utf-8")
                    with self.assertRaisesRegex(train40.Refused, "invalid_baseline_validation"):
                        train53_cuda._load_baseline_validation(path, snap)

            # Non-dict JSON root refused.
            path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
            with self.assertRaisesRegex(train40.Refused, "malformed_metadata"):
                train53_cuda._load_baseline_validation(path, snap)

            # Bool prompt count, wrong count, missing/non-dict slice, and bad inner fields refused.
            bool_prompts = json.loads(json.dumps(valid_payload))
            bool_prompts["baseline_validation"]["overall"]["prompts"] = True
            wrong_count = json.loads(json.dumps(valid_payload))
            wrong_count["baseline_validation"]["overall"]["prompts"] = 12
            missing_slice = json.loads(json.dumps(valid_payload))
            missing_slice["baseline_validation"]["by_slice"].pop("missing")
            nondict_slice = json.loads(json.dumps(valid_payload))
            nondict_slice["baseline_validation"]["by_slice"]["missing"] = "bad"
            missing_acc = json.loads(json.dumps(valid_payload))
            missing_acc["baseline_validation"]["overall"].pop("accuracy")
            bool_acc = json.loads(json.dumps(valid_payload))
            bool_acc["baseline_validation"]["by_slice"]["missing"]["accuracy"] = True
            nan_skew = json.loads(json.dumps(valid_payload))
            nan_skew["baseline_validation"]["overall"]["ab_skew"] = float("nan")
            out_of_range_share = json.loads(json.dumps(valid_payload))
            out_of_range_share["baseline_validation"]["overall"]["max_choice_share"] = 1.5
            bad_choice_sum = json.loads(json.dumps(valid_payload))
            bad_choice_sum["baseline_validation"]["overall"]["choice_counts"]["A"] = 1
            bool_choice = json.loads(json.dumps(valid_payload))
            bool_choice["baseline_validation"]["overall"]["choice_counts"]["A"] = True
            for label, bad in (
                ("bool_prompts", bool_prompts),
                ("wrong_count", wrong_count),
                ("missing_slice", missing_slice),
                ("nondict_slice", nondict_slice),
                ("missing_acc", missing_acc),
                ("bool_acc", bool_acc),
                ("nan_skew", nan_skew),
                ("out_of_range_share", out_of_range_share),
                ("bad_choice_sum", bad_choice_sum),
                ("bool_choice", bool_choice),
            ):
                with self.subTest(case=label):
                    path.write_text(json.dumps(bad), encoding="utf-8")
                    with self.assertRaisesRegex(train40.Refused, "invalid_baseline_validation"):
                        train53_cuda._load_baseline_validation(path, snap)

    def test_compare_candidates_rejects_mismatched_or_invalid_quantization(self):
        good = _make_validation(
            {"property_switch": 0.90, "prefix_distractor": 0.85, "conflict": 0.95, "missing": 0.95},
            {"A": 127, "B": 128, "N": 129},
            both_orders=0.88,
        )
        r_nf4_a = _fake_report("a", 24, 1e-4, self.baseline, good)
        r_nf4_a["quantization"] = "nf4_double_fp16"
        r_nf4_b = _fake_report("b", 48, 1e-4, self.baseline, good)
        r_nf4_b["quantization"] = "nf4_double_fp16"
        r_fp16 = _fake_report("c", 96, 1e-4, self.baseline, good)
        r_fp16["quantization"] = "fp16"
        r_missing = _fake_report("d", 96, 1e-4, self.baseline, good)

        # Matching quantization succeeds and propagates into comparison JSON and markdown.
        comp = train53.compare_candidates([r_nf4_a, r_nf4_b])
        self.assertEqual(comp["recommended_candidate"], "a")
        self.assertEqual(comp["quantization"], "nf4_double_fp16")
        self.assertIn("**Quantization:** `nf4_double_fp16`", train53.render_comparison_markdown(comp))

        # Mixed quantization or partially missing quantization refused.
        with self.assertRaisesRegex(train40.Refused, "quantization_mismatch"):
            train53.compare_candidates([r_nf4_a, r_fp16])
        with self.assertRaisesRegex(train40.Refused, "quantization_mismatch"):
            train53.compare_candidates([r_nf4_a, r_missing])

        # Non-string, bool, empty, whitespace-only, or padded quantization refused.
        for bad_val in (4, True, "", "   ", " nf4_double_fp16 "):
            with self.subTest(bad_quantization=bad_val):
                bad = _fake_report("e", 96, 1e-4, self.baseline, good)
                bad["quantization"] = bad_val
                with self.assertRaisesRegex(train40.Refused, "invalid_quantization"):
                    train53.compare_candidates([bad])

    def test_adapter_config_matches_nf4_evaluator_contract(self):
        profile = evaluate.APPROVED_BASES["qwen2.5-3b"]
        with tempfile.TemporaryDirectory() as tmp:
            adapter = Path(tmp)
            config = {
                **train53.LORA_CONFIG,
                "peft_type": "LORA",
                "base_model_name_or_path": profile["model_id"],
                "revision": profile["revision"],
            }
            (adapter / "adapter_config.json").write_text(json.dumps(config), encoding="utf-8")
            nf4._check_adapter(adapter, profile)


if __name__ == "__main__":
    unittest.main()
