"""Guarded, offline Sprint 40 snapshot preflight (no ML imports or weight loading)."""
from __future__ import annotations

import argparse
from hashlib import file_digest
import json
from pathlib import Path
import re
import stat

MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}/[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
REVISION = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
SHARD = re.compile(r"model-[0-9]{5}-of-[0-9]{5}\.safetensors")
SAFE_METADATA = {
    "config.json", "generation_config.json", "tokenizer.json", "tokenizer_config.json",
    "special_tokens_map.json", "vocab.json", "merges.txt", "model.safetensors.index.json",
}
CHUNK = 2**20


class Refused(ValueError):
    """Stable, path-free diagnostic; no fallback should be attempted."""


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Refused("duplicate_json_key")
        result[key] = value
    return result


def json_file(path: Path, limit: int = 32 * CHUNK) -> dict:
    try:
        with path.open("rb") as fd:
            raw = fd.read(limit + 1)
        if len(raw) > limit:
            raise Refused("metadata_too_large")
        value = json.loads(raw, object_pairs_hook=_unique_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        raise Refused("malformed_metadata") from None
    if not isinstance(value, dict):
        raise Refused("malformed_metadata")
    return value


def _no_remote_config(value) -> None:
    if isinstance(value, dict):
        if {"auto_map", "custom_pipelines", "_auto_class"}.intersection(value):
            raise Refused("custom_code_config")
        for item in value.values():
            _no_remote_config(item)
    elif isinstance(value, list):
        for item in value:
            _no_remote_config(item)


def parameter_count(config: dict) -> int:
    if config.get("model_type") != "qwen2" or config.get("architectures") != ["Qwen2ForCausalLM"]:
        raise Refused("unsupported_architecture")
    def dim(key, cap):
        value = config.get(key)
        if type(value) is not int or not 0 < value <= cap:
            raise Refused("invalid_dimensions")
        return value

    h = dim("hidden_size", 8192)
    n = dim("num_hidden_layers", 64)
    m = dim("intermediate_size", 65536)
    a = dim("num_attention_heads", 128)
    k = dim("num_key_value_heads", 128)
    v = dim("vocab_size", 260000)
    if h % a or a % k or ("head_dim" in config and config["head_dim"] != h // a):
        raise Refused("invalid_dimensions")
    tied = config.get("tie_word_embeddings")
    if type(tied) is not bool:
        raise Refused("invalid_weight_tie")
    kv = k * (h // a)
    attention = 2 * h * h + 2 * h * kv + h + 2 * kv
    total = v * h * (1 if tied else 2) + n * (attention + 3 * h * m + 2 * h) + h
    if not 2_500_000_000 <= total <= 3_500_000_000:
        raise Refused("outside_3b_envelope")
    return total


def verify_snapshot(snapshot: Path, manifest: Path, model: str, revision: str) -> tuple[Path, dict]:
    if not MODEL_ID.fullmatch(model) or not REVISION.fullmatch(revision):
        raise Refused("invalid_model_identity")
    if not snapshot.is_dir() or snapshot.is_symlink() or not manifest.is_file() or manifest.is_symlink():
        raise Refused("invalid_snapshot_or_manifest")
    snapshot = snapshot.resolve(strict=True)
    if manifest.resolve(strict=True).is_relative_to(snapshot):
        raise Refused("manifest_must_be_external")
    declared = json_file(manifest, CHUNK)
    if set(declared) != {"model_id", "revision", "files"} or (
        declared["model_id"], declared["revision"]
    ) != (model, revision):
        raise Refused("manifest_identity_mismatch")
    expected = declared["files"]
    if not isinstance(expected, dict):
        raise Refused("malformed_manifest")
    paths = list(snapshot.iterdir())
    if len(paths) > 48:
        raise Refused("unexpected_snapshot_file")
    if {p.name for p in paths} != set(expected):
        raise Refused("manifest_file_set_mismatch")
    shards = set()
    for p in sorted(paths):
        if not stat.S_ISREG(p.lstat().st_mode):
            raise Refused("nonregular_snapshot_file")
        if p.name == "model.safetensors" or SHARD.fullmatch(p.name):
            shards.add(p.name)
        elif p.name not in SAFE_METADATA:
            raise Refused("unexpected_snapshot_file")
        info = expected[p.name]
        if not isinstance(info, dict) or set(info) != {"size", "sha256"} or (
            type(info["size"]) is not int or info["size"] <= 0
            or not isinstance(info["sha256"], str) or not DIGEST.fullmatch(info["sha256"])
        ):
            raise Refused("malformed_manifest")
        with p.open("rb") as fd:
            seen = file_digest(fd, "sha256").hexdigest()
        if p.stat().st_size != info["size"] or seen != info["sha256"]:
            raise Refused("snapshot_hash_mismatch")
    if not {"config.json", "tokenizer_config.json", "tokenizer.json"}.issubset(expected):
        raise Refused("missing_model_metadata")
    index = "model.safetensors.index.json"
    if "model.safetensors" in shards:
        if len(shards) != 1 or index in expected:
            raise Refused("ambiguous_model_weights")
    else:
        if not shards or index not in expected:
            raise Refused("missing_model_weights")
        weight_map = json_file(snapshot / index).get("weight_map")
        if not isinstance(weight_map, dict) or not all(isinstance(x, str) for x in weight_map.values()):
            raise Refused("invalid_shard_index")
        if set(weight_map.values()) != shards:
            raise Refused("invalid_shard_index")
    config = json_file(snapshot / "config.json")
    _no_remote_config(config)
    tokenizer = json_file(snapshot / "tokenizer_config.json")
    _no_remote_config(tokenizer)
    if tokenizer.get("tokenizer_class") not in (None, "Qwen2Tokenizer", "Qwen2TokenizerFast"):
        raise Refused("unsupported_tokenizer")
    return snapshot, {
        "model_id": model, "revision": revision, "parameters": parameter_count(config),
        "files": expected,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--run", action="store_true", help="Request an explicit local CUDA trial")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.run != (args.output is not None):
        parser.error("--run and --output must be supplied together")
    try:
        snapshot, verified = verify_snapshot(args.snapshot, args.manifest, args.model_id, args.revision)
        if args.run:
            from .train40_cuda import trial
            report = trial(snapshot, args.manifest, verified, args.output)
        else:
            report = {"status": "snapshot_verified", "ran_cuda": False, **verified}
        print(json.dumps(report, sort_keys=True))
        return 0
    except Refused as e:
        print(json.dumps({"status": "blocked", "reason": str(e)}))
        return 2
    except (OSError, RuntimeError, RecursionError, TypeError):
        print(json.dumps({"status": "blocked", "reason": "local_operation_failed"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
