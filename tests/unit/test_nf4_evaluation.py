"""NF4 evaluator contract, with no ML dependency, GPU or model downloads."""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from experiments.adapter import evaluate as ev, nf4, pilot
from nova.evaluation import run_record as rr


PROFILE = "qwen2.5-3b"
IDS = [362, 425, 451]
RUNTIME = dict(device="cuda:0 fixture", torch="fixture", cuda="12.6", bitsandbytes="fixture",
               batch_size=1, max_tokens=512, quantization="nf4_double_fp16", nf4_source_sha256="a" * 64)


def args(tmp_path):
    return ["--nf4", "--split", "test_ood", "--out", str(tmp_path / "record.json"),
            "--base-profile", PROFILE, "--snapshot", str(tmp_path / "snapshot")]


def test_explicit_qwen_only(tmp_path):
    with pytest.raises(SystemExit):
        ev.main(args(tmp_path)[:5])
    with pytest.raises(SystemExit):
        ev.main(args(tmp_path) + ["--propose-profile", "new"])


def test_unverified_snapshot_never_loads(tmp_path, monkeypatch):
    monkeypatch.setattr(nf4, "load", lambda *a: pytest.fail("loaded"))
    with pytest.raises(ValueError, match="snapshot"):
        ev.main(args(tmp_path))


def test_shares_pilot_lock(tmp_path):
    with pilot.exclusive_run(tmp_path / "train"):
        with pytest.raises(RuntimeError, match="lock"):
            ev.main(args(tmp_path))


def stub_loader(monkeypatch, guard):
    def load(snapshot, adapter, output, profile, boundaries):
        assert profile == ev.APPROVED_BASES[PROFILE]
        assert adapter is None
        return lambda prompts: [[1., 2., 3.]] * len(prompts), RUNTIME, IDS, guard
    monkeypatch.setattr(nf4, "load", load)
    monkeypatch.setattr(ev, "torch_scorer", lambda *a, **kw: pytest.fail("unquantized fallback"))
    check = MagicMock()
    monkeypatch.setattr(ev, "validate_snapshot", check)
    return check


def test_last_guard_can_stop_publication(tmp_path, monkeypatch):
    def stop():
        raise nf4.Refused("ac_power_unconfirmed")
    check = stub_loader(monkeypatch, stop)
    with pytest.raises(SystemExit, match="ac_power_unconfirmed"):
        ev.main(args(tmp_path))
    assert check.call_count == 2
    assert not (tmp_path / "record.json").exists()


def test_record_and_resealed_metadata(tmp_path, monkeypatch, heldout_dataset):
    stub_loader(monkeypatch, lambda: None)
    ev.main(args(tmp_path))
    record = json.loads((tmp_path / "record.json").read_bytes())
    assert record["runtime"] == RUNTIME and record["adapter_sha256"] is None
    rr.verify_record(record, heldout_dataset)
    for key, value in [("quantization", "fp16"), ("device", "cpu"), ("batch_size", True),
                       ("max_tokens", 513), ("bitsandbytes", ""), ("nf4_source_sha256", "bad")]:
        record["runtime"] = {**RUNTIME, key: value}
        record["record_sha256"] = rr.record_digest(record)
        record["run_id"] = record["record_sha256"][:24]
        with pytest.raises(rr.RunRecordError, match="NF4"):
            rr.verify_record(record, heldout_dataset)


def test_adapter_identity_checked_before_gpu(tmp_path):
    profile = ev.APPROVED_BASES[PROFILE]
    config = dict(base_model_name_or_path=profile["model_id"], revision=profile["revision"],
                  peft_type="LORA", task_type="CAUSAL_LM", r=8, target_modules=["v_proj", "q_proj"])
    path = tmp_path / "adapter_config.json"
    path.write_text(json.dumps(config))
    nf4._check_adapter(tmp_path, profile)
    for field in ("revision", "base_model_name_or_path", "peft_type", "auto_mapping"):
        path.write_text(json.dumps({**config, field: "wrong"}))
        with pytest.raises(nf4.Refused, match="incompatible_adapter"):
            nf4._check_adapter(tmp_path, profile)


def test_prompt_limit_and_guard_between_forwards(monkeypatch):
    tokenizer = MagicMock()
    tokens = tokenizer.return_value
    tokens.input_ids.shape = (1, 513)
    forward = MagicMock()
    monkeypatch.setattr(nf4, "_choice_logits", forward)
    guard = MagicMock()
    inputs = (["first", "second"], tokenizer, object(), object(), IDS, lambda *a: IDS, guard)
    with pytest.raises(nf4.Refused, match="token_budget"):
        nf4._score(*inputs)
    forward.assert_not_called()
    tokens.input_ids.shape = (1, 512)
    guard.side_effect = [None, nf4.Refused("gpu_temperature")]
    with pytest.raises(nf4.Refused, match="gpu_temperature"):
        nf4._score(*inputs)
    forward.assert_called_once()


def test_reject_offload_and_wrong_quantization():
    layer = SimpleNamespace(compute_dtype="fp16", weight=SimpleNamespace(quant_type="nf4", compress_statistics=True))
    bnb = SimpleNamespace(nn=SimpleNamespace(Linear4bit=SimpleNamespace))
    torch = SimpleNamespace(float16="fp16")
    device = SimpleNamespace(type="cuda")
    model = SimpleNamespace(is_loaded_in_4bit=True, modules=lambda: [layer],
                            parameters=lambda: [SimpleNamespace(device=device)])
    nf4._check_model(model, torch, bnb)
    for attr, key, bad in [(device, "type", "cpu"), (layer.weight, "quant_type", "fp4"),
                           (layer.weight, "compress_statistics", False), (layer, "compute_dtype", "bf16")]:
        original = getattr(attr, key)
        setattr(attr, key, bad)
        with pytest.raises(nf4.Refused, match="four_bit_cuda_only"):
            nf4._check_model(model, torch, bnb)
        setattr(attr, key, original)


@pytest.mark.parametrize("with_adapter", [False, True])
def test_loader_settings_and_inference_only(monkeypatch, tmp_path, with_adapter):
    import sys

    for key in ("CUDA_VISIBLE_DEVICES", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE",
                "HF_HUB_DISABLE_TELEMETRY", "TOKENIZERS_PARALLELISM"):
        monkeypatch.delenv(key, raising=False)
    torch, bnb, hf, peft = [MagicMock() for _ in range(4)]
    for name, module in zip(("torch", "bitsandbytes", "transformers", "peft"), (torch, bnb, hf, peft)):
        monkeypatch.setitem(sys.modules, name, module)
    torch.__version__ = bnb.__version__ = "fixture"
    torch.cuda.is_available.return_value = True
    torch.cuda.device_count.return_value = 1
    monkeypatch.setattr(nf4, "_gpu", lambda: ("GPU-123", 42, 4200))
    check = MagicMock()
    monkeypatch.setattr(nf4, "_guard", check)
    monkeypatch.setattr(nf4, "_probe", MagicMock())
    monkeypatch.setattr(nf4, "_check_model", MagicMock())
    monkeypatch.setattr(nf4, "_check_adapter", MagicMock())
    snapshot, out = tmp_path / "snapshot", tmp_path / "out"
    adapter = tmp_path / "adapter" if with_adapter else None
    _, runtime, ids, guard = nf4.load(snapshot, adapter, out, ev.APPROVED_BASES[PROFILE], lambda *a: IDS)
    guard()
    assert ids == IDS and runtime["quantization"] == "nf4_double_fp16"
    assert [call.args[-1] for call in check.call_args_list] == [3600, 256, 256, 256, 256]
    hf.BitsAndBytesConfig.assert_called_once_with(
        load_in_4bit=True, bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16)
    loader = hf.AutoModelForCausalLM.from_pretrained
    loader.assert_called_once_with(snapshot, local_files_only=True, trust_remote_code=False,
                                   use_safetensors=True, quantization_config=hf.BitsAndBytesConfig.return_value,
                                   device_map={"": 0}, dtype=torch.float16)
    attach = peft.PeftModel.from_pretrained
    if with_adapter:
        attach.assert_called_once_with(loader.return_value, adapter, local_files_only=True, is_trainable=False)
        attach.return_value.eval.assert_called_once_with()
    else:
        attach.assert_not_called()
        loader.return_value.eval.assert_called_once_with()
    torch.cuda.is_available.return_value = False
    with pytest.raises(nf4.Refused, match="one_cuda_device_required"):
        nf4.load(snapshot, adapter, out, ev.APPROVED_BASES[PROFILE], lambda *a: IDS)
    assert loader.call_count == 1
