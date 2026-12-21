"""Sprint 49: AST guard preventing cross-test-module imports and helper sanity checks."""
from __future__ import annotations

import ast
import datetime
from pathlib import Path
from typing import Optional

import pytest

from nova.evaluation import run_record as rr
from nova.learning.schemas import VerificationState
from tests.helpers import evaluation as eval_helpers
from tests.helpers import training as train_helpers

TESTS_ROOT = Path(__file__).resolve().parents[1]


def _is_test_module_name(name: str) -> bool:
    return name.startswith("test_") or name.endswith("_test")


def _module_file_exists(module_parts: list[str]) -> bool:
    if not module_parts or module_parts[0] != "tests":
        return False
    base = TESTS_ROOT.parent.joinpath(*module_parts)
    return base.with_suffix(".py").is_file() or (base / "__init__.py").is_file()


def _is_dynamic_test_import(node: ast.Call) -> Optional[str]:
    if not node.args or not isinstance(node.args[0], ast.Constant) or not isinstance(node.args[0].value, str):
        return None
    target = node.args[0].value
    is_import_call = (
        (isinstance(node.func, ast.Name) and node.func.id == "__import__")
        or (isinstance(node.func, ast.Attribute) and node.func.attr == "import_module")
    )
    if not is_import_call:
        return None
    parts = [p for p in target.lstrip(".").split(".") if p]
    if target.startswith(".") and any(_is_test_module_name(p) for p in parts):
        return target
    if parts and parts[0] == "tests" and any(_is_test_module_name(p) for p in parts[1:]):
        return target
    return None


def find_cross_test_imports(source: str, *, source_path: Optional[Path] = None) -> list[tuple[int, str]]:
    """Return (lineno, target) for every import referencing a test_* / *_test module under tests/."""
    tree = ast.parse(source)
    violations: list[tuple[int, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] == "tests" and any(_is_test_module_name(p) for p in parts[1:]):
                    violations.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            parts = [p for p in module.split(".") if p]
            in_tests_scope = node.level > 0 or (bool(parts) and parts[0] == "tests")
            if not in_tests_scope:
                continue
            if any(_is_test_module_name(p) for p in parts):
                prefix = "." * node.level + module
                violations.append((node.lineno, prefix))
                continue
            for alias in node.names:
                if not _is_test_module_name(alias.name):
                    continue
                if node.level > 0:
                    prefix = "." * node.level + (f"{module}." if module else "")
                    violations.append((node.lineno, f"{prefix}{alias.name}"))
                elif source_path is None or _module_file_exists(parts + [alias.name]) or not (
                    len(parts) >= 2 and parts[1] == "helpers"
                ):
                    prefix = f"{module}." if module else ""
                    violations.append((node.lineno, f"{prefix}{alias.name}"))
        elif isinstance(node, ast.Call):
            dynamic = _is_dynamic_test_import(node)
            if dynamic is not None:
                violations.append((node.lineno, f"dynamic:{dynamic}"))
    return sorted(violations)


def test_no_cross_test_module_imports():
    offenders: list[str] = []
    for path in sorted(TESTS_ROOT.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        for lineno, target in find_cross_test_imports(source, source_path=path):
            rel = path.relative_to(TESTS_ROOT.parent).as_posix()
            offenders.append(f"{rel}:{lineno}: imports {target}")
    assert not offenders, "Cross-test-module imports found:\n" + "\n".join(offenders)


def test_isolation_guard_detects_all_patterns_and_ignores_false_positives():
    sample = "\n".join([
        "import tests.unit.test_alpha",
        "from tests.unit.test_beta import helper",
        "from .test_gamma import helper as h",
        "from . import test_delta",
        "def f():",
        "    from tests.unit import test_epsilon",
        "import importlib",
        "importlib.import_module('tests.unit.test_zeta')",
        "__import__('tests.unit.eta_test')",
        "from tests.helpers.evaluation import run",
        "from third_party.test_utils import helper_fn",
        "from tests_support.utils import helper_fn",
        "from tests.helpers.fake_mod import test_helper_symbol",
    ])
    found = find_cross_test_imports(sample, source_path=TESTS_ROOT / "unit" / "sample.py")
    assert found == [
        (1, "tests.unit.test_alpha"),
        (2, "tests.unit.test_beta"),
        (3, ".test_gamma"),
        (4, ".test_delta"),
        (6, "tests.unit.test_epsilon"),
        (8, "dynamic:tests.unit.test_zeta"),
        (9, "dynamic:tests.unit.eta_test"),
    ]


def test_shared_evaluation_helpers_produce_valid_records(heldout_dataset, tmp_path, monkeypatch):
    legacy = eval_helpers.run()
    assert rr.verify_record(legacy, heldout_dataset) is legacy
    assert eval_helpers.reseal(legacy)["record_sha256"] == legacy["record_sha256"]

    stamps = iter([
        datetime.datetime(2026, 12, 21, 6, 0, tzinfo=datetime.timezone.utc),
        datetime.datetime(2026, 12, 21, 6, 0, 12, tzinfo=datetime.timezone.utc),
    ])
    custom = eval_helpers.run(clock=lambda: next(stamps))
    assert custom["started_utc"] == "2026-12-21T06:00:00+00:00"
    assert custom["finished_utc"] == "2026-12-21T06:00:12+00:00"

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
    assert cmp.overall_delta == pytest.approx(0.1)


def test_shared_training_helper_produces_verified_sample():
    sample = train_helpers.create_sample(7)
    assert sample.verification_state == VerificationState.VERIFIED
    assert sample.provenance.lineage_hash == "hash_0007"
