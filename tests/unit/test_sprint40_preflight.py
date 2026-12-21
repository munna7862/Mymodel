import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import DEFAULT, MagicMock, patch

from experiments.adapter import train40 as cli
from experiments.adapter import train40_cuda as cuda
from nova.training.model_registry import artifact_sha256


CONFIG = dict(model_type="qwen2", architectures=["Qwen2ForCausalLM"], hidden_size=2048,
              num_hidden_layers=36, intermediate_size=11008, num_attention_heads=16,
              num_key_value_heads=2, vocab_size=151936, tie_word_embeddings=True)


class ChoiceLogitsTest(unittest.TestCase):
    def test_only_forward_uses_cuda_fp16(self):
        torch = MagicMock()
        model = MagicMock()
        logits = model.return_value.logits
        active = False

        @contextlib.contextmanager
        def autocast(*, device_type, dtype):
            nonlocal active
            self.assertEqual(device_type, "cuda")
            self.assertIs(dtype, torch.float16)
            active = True
            try:
                yield
            finally:
                active = False

        torch.autocast = autocast

        def forward(**kwargs):
            self.assertTrue(active)
            return DEFAULT

        def outside_autocast(*args):
            self.assertFalse(active)
            return DEFAULT

        model.side_effect = forward
        logits.__getitem__.side_effect = outside_autocast
        selected = logits.__getitem__.return_value
        selected.float.side_effect = outside_autocast
        values = selected.float.return_value
        torch.isfinite.side_effect = outside_autocast
        torch.isfinite.return_value.all.return_value.item.return_value = True
        result = cuda._choice_logits(torch, model, {"input_ids": 42}, (3, 1, 2))
        model.assert_called_once_with(input_ids=42, use_cache=False, logits_to_keep=1)
        logits.__getitem__.assert_called_once_with((slice(None), -1, [3, 1, 2]))
        selected.float.assert_called_once_with()
        self.assertIs(result, values)
        torch.isfinite.assert_called_once_with(values)

    def test_nonfinite_choice_logits_still_refused(self):
        torch = MagicMock()
        torch.isfinite.return_value.all.return_value.item.return_value = False
        with self.assertRaisesRegex(cli.Refused, "nonfinite_logits"):
            cuda._choice_logits(torch, MagicMock(), {}, (1, 2, 3))


class Sprint40Test(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.model = self.root / "model"
        self.model.mkdir()
        self.manifest = self.root / "manifest.json"
        self.ident = "Qwen/Qwen2.5-3B-Instruct"
        self.rev = "a" * 40
        self.cfg = dict(CONFIG)
        self.write("config.json", self.cfg)
        self.write("tokenizer_config.json", {"tokenizer_class": "Qwen2Tokenizer"})
        self.write("tokenizer.json", {})
        # Deliberately not real weights: preflight validates identity, not tensor contents.
        self.write("model.safetensors", b"offline fixture")
        self.seal()

    def write(self, name, value):
        if not isinstance(value, bytes):
            value = json.dumps(value).encode()
        (self.model / name).write_bytes(value)

    def seal(self):
        files = {}
        for p in self.model.iterdir():
            blob = p.read_bytes()
            files[p.name] = dict(size=len(blob), sha256=sha256(blob).hexdigest())
        self.manifest.write_text(json.dumps(dict(model_id=self.ident, revision=self.rev, files=files)))

    def verify(self):
        return cli.verify_snapshot(self.model, self.manifest, self.ident, self.rev)

    def args(self):
        return ["--model-id", self.ident, "--revision", self.rev,
                "--snapshot", str(self.model), "--manifest", str(self.manifest)]

    def test_default_no_cuda_probe_no_paths(self):
        buf = io.StringIO()
        with patch.object(cuda, "trial", side_effect=AssertionError), contextlib.redirect_stdout(buf):
            self.assertEqual(cli.main(self.args()), 0)
        report = json.loads(buf.getvalue())
        self.assertFalse(report["ran_cuda"])
        self.assertGreater(report["parameters"], 3_000_000_000)
        self.assertNotIn(str(self.root), buf.getvalue())

    def test_hash_mismatch_even_same_size(self):
        self.write("model.safetensors", b"changed fixture")
        with self.assertRaisesRegex(cli.Refused, "hash_mismatch"):
            self.verify()

    def test_sealed_unsafe_files_rejected(self):
        for name in ["pytorch_model.bin", "helper.py", "state.pt", "data.pkl"]:
            with self.subTest(name=name):
                self.write(name, b"blocked")
                self.seal()
                with self.assertRaisesRegex(cli.Refused, "unexpected_snapshot_file"):
                    self.verify()
                (self.model / name).unlink()

    def test_architecture_size_and_custom_code(self):
        for values, reason in [
            ({"architectures": ["Other"]}, "unsupported_architecture"),
            ({"num_hidden_layers": 1}, "outside_3b_envelope"),
            ({"num_attention_heads": 15}, "invalid_dimensions"),
            ({"extra": {"auto_map": {}}}, "custom_code_config"),
        ]:
            self.write("config.json", {**self.cfg, **values})
            self.seal()
            with self.assertRaisesRegex(cli.Refused, reason):
                self.verify()

    def test_shard_index_cannot_point_outside(self):
        (self.model / "model.safetensors").unlink()
        name = "model-00001-of-00001.safetensors"
        self.write(name, b"fixture")
        self.write("model.safetensors.index.json", {"weight_map": {"xyz": "../other.safetensors"}})
        self.seal()
        with self.assertRaisesRegex(cli.Refused, "invalid_shard_index"):
            self.verify()
        self.write("model.safetensors.index.json", {"weight_map": {"xyz": name}})
        self.seal()
        self.verify()

    def test_external_manifest_required(self):
        bad = self.model / "manifest.json"
        bad.write_bytes(self.manifest.read_bytes())
        with self.assertRaisesRegex(cli.Refused, "manifest_must_be_external"):
            cli.verify_snapshot(self.model, bad, self.ident, self.rev)

    def test_output_cannot_touch_snapshot(self):
        with self.assertRaisesRegex(cli.Refused, "invalid_output"):
            cuda._target(self.model, self.manifest, self.model / "new")
        with self.assertRaisesRegex(cli.Refused, "invalid_output"):
            cuda._target(self.model, self.manifest, self.manifest)

    def test_ambiguous_windows_output_leaf_refused(self):
        for name in ("run.", "run ", "run:stream"):
            with self.subTest(name=name), self.assertRaisesRegex(cli.Refused, "invalid_output"):
                cuda._target(self.model, self.manifest, self.root / name)

    def test_output_resolves_existing_parent_not_missing_leaf(self):
        actual_resolve = Path.resolve
        output = self.root / "new"
        expected = actual_resolve(self.root, strict=True) / output.name

        def existing_only(path, *args, **kwargs):
            if path == output:
                raise AssertionError("do not resolve the missing output leaf")
            self.assertTrue(kwargs.get("strict"))
            return actual_resolve(path, *args, **kwargs)

        with patch.object(Path, "resolve", existing_only):
            self.assertEqual(cuda._target(self.model, self.manifest, output), expected)

    def test_artifact_metadata_no_machine_path(self):
        adapter = self.root / "adapter"
        adapter.mkdir()
        path = adapter / "adapter_config.json"
        path.write_text(json.dumps({"base_model_name_or_path": str(self.model), "auto_mapping": None}))
        (adapter / "adapter_model.safetensors").write_bytes(b"synthetic artifact fixture")
        (adapter / "README.md").write_text("generated")
        _, verified = self.verify()
        cuda._artifact(adapter, verified)
        self.assertEqual(json.loads(path.read_text())["base_model_name_or_path"], self.ident)
        self.assertNotIn(str(self.root), path.read_text())
        self.assertFalse((adapter / "README.md").exists())
        report = cuda._adapter_report(adapter)
        self.assertEqual(report["adapter_sha256"], artifact_sha256(adapter))
        self.assertEqual(report["adapter_files_sha256"], {
            name: sha256((adapter / name).read_bytes()).hexdigest()
            for name in ("adapter_config.json", "adapter_model.safetensors")
        })

    def test_explicit_run_missing_gpu_stops_before_framework_import(self):
        buf = io.StringIO()
        with patch.object(cuda, "_gpu", side_effect=cli.Refused("nvidia_telemetry_unavailable")), contextlib.redirect_stdout(buf):
            self.assertEqual(cli.main(self.args() + ["--run", "--output", str(self.root / "out")]), 2)
        self.assertEqual(json.loads(buf.getvalue())["reason"], "nvidia_telemetry_unavailable")
        self.assertFalse((self.root / "out").exists())

    def test_reload_returns_same_predictions_or_refuses(self):
        from unittest.mock import Mock
        model = Mock()
        artifact = self.root / "adapter"
        cuda._check_reload(model, artifact, lambda: [0, 1], [0, 1])
        model.load_adapter.assert_called_once_with(str(artifact), adapter_name="verify_saved",
                                                   is_trainable=False, local_files_only=True)
        model.set_adapter.assert_called_once_with("verify_saved")
        with self.assertRaisesRegex(cli.Refused, "saved_adapter_predictions_changed"):
            cuda._check_reload(model, artifact, lambda: [0, 2], [0, 1])

    def test_hardware_limits(self):
        battery = SimpleNamespace(power_plugged=True)
        psutil = SimpleNamespace(sensors_battery=lambda: battery,
                                  virtual_memory=lambda: SimpleNamespace(available=9000 * cuda.MIB))
        output = self.root / "out"
        with patch.object(cuda.shutil, "disk_usage", return_value=SimpleNamespace(free=3000 * cuda.MIB)):
            with patch.object(cuda, "_gpu", return_value=("id", 70, 3800)):
                self.assertEqual(cuda._guard(psutil, output, float("inf"), "id", 3600)["temperature_c"], 70)
                battery.power_plugged = False
                with self.assertRaisesRegex(cli.Refused, "ac_power"):
                    cuda._guard(psutil, output, float("inf"), "id", 3600)
                battery.power_plugged = True
            with patch.object(cuda, "_gpu", return_value=("id", 80, 3800)):
                with self.assertRaisesRegex(cli.Refused, "temperature"):
                    cuda._guard(psutil, output, float("inf"), "id", 3600)
            with patch.object(cuda, "_gpu", return_value=("id", 70, 3500)):
                with self.assertRaisesRegex(cli.Refused, "vram"):
                    cuda._guard(psutil, output, float("inf"), "id", 3600)
            with self.assertRaisesRegex(cli.Refused, "time_budget"):
                cuda._guard(psutil, output, 0, "id", 3600)


if __name__ == "__main__":
    unittest.main()
