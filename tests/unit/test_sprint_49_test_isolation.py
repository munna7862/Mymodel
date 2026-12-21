"""Sprint 49: AST guard preventing cross-test-module imports and helper sanity checks."""
from __future__ import annotations

import ast
from pathlib import Path

from nova.evaluation import run_record as rr
from nova.learning.schemas import VerificationState
from tests.helpers import evaluation as eval_helpers
from tests.helpers import training as train_helpers

TESTS_ROOT = Path(__file__).resolve().parents[1]


def find_cross_test_imports(source: str) -> list[tuple[int, str]]:
    """Return (lineno, target) for every import referencing a test_* module."""
    tree = ast.parse(source)
    violations: list[tuple[int, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if any(part.startswith("test_") for part in parts):
                    violations.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            parts = [p for p in module.split(".") if p]
            if any(part.startswith("test_") for part in parts):
                prefix = "." * node.level + module
                violations.append((node.lineno, prefix))
            elif node.level > 0 or module.startswith("tests"):
                for alias in node.names:
                    if alias.name.startswith("test_"):
                        prefix = "." * node.level + (f"{module}." if module else "")
                        violations.append((node.lineno, f"{prefix}{alias.name}"))
    return sorted(violations)


def test_no_cross_test_module_imports():
    offenders: list[str] = []
    for path in sorted(TESTS_ROOT.rglob("test_*.py")):
        source = path.read_text(encoding="utf-8")
        for lineno, target in find_cross_test_imports(source):
            rel = path.relative_to(TESTS_ROOT.parent).as_posix()
            offenders.append(f"{rel}:{lineno}: imports {target}")
    assert not offenders, "Cross-test-module imports found:\n" + "\n".join(offenders)


def test_isolation_guard_detects_all_patterns():
    sample = "\n".join([
        "import tests.unit.test_alpha",
        "from tests.unit.test_beta import helper",
        "from .test_gamma import helper as h",
        "from . import test_delta",
        "def f():",
        "    from tests.unit import test_epsilon",
        "from tests.helpers.evaluation import run",
    ])
    found = find_cross_test_imports(sample)
    assert found == [
        (1, "tests.unit.test_alpha"),
        (2, "tests.unit.test_beta"),
        (3, ".test_gamma"),
        (4, ".test_delta"),
        (6, "tests.unit.test_epsilon"),
    ]


def test_shared_evaluation_helpers_produce_valid_records(heldout_dataset, tmp_path, monkeypatch):
    legacy = eval_helpers.run()
    assert rr.verify_record(legacy, heldout_dataset) is legacy
    assert eval_helpers.reseal(legacy)["record_sha256"] == legacy["record_sha256"]

    monkeypatch.setitem(rr.APPROVED_BASES, "fake-3b", eval_helpers.FAKE)
    monkeypatch.setitem(eval_helpers.harness.APPROVED_BASES, "fake-3b", eval_helpers.FAKE)
    profiled = eval_helpers.run(profile="fake-3b", tokens=eval_helpers.FAKE["choice_token_ids"])
    assert profiled["base"]["profile"] == "fake-3b"
    assert rr.verify_record(profiled, heldout_dataset) is profiled

    adapter = eval_helpers.adapter_dir(tmp_path)
    assert (adapter / "adapter_config.json").is_file()
    assert (adapter / "adapter_model.safetensors").is_file()

    snap = eval_helpers.snapshot(tmp_path)
    assert {p.name for p in snap.iterdir()} == set(eval_helpers.FAKE_FILES)

    cmp = eval_helpers.compare(eval_helpers.report("base", 0.8), eval_helpers.report("cand", 0.9))
    assert cmp.overall_delta == 0.9 - 0.8


def test_shared_training_helper_produces_verified_sample():
    sample = train_helpers.create_sample(7)
    assert sample.verification_state == VerificationState.VERIFIED
    assert sample.provenance.lineage_hash == "hash_0007"
