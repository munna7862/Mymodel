# Sprint 49 Test Cases Catalog — Shared Test Fixtures & Test Isolation

| ID | Story | Test Case | Expected Result |
| --- | --- | --- | --- |
| TC-49-01 | 49.3 | AST scan of all `*.py` files under `tests/` | Zero static (`import` / `from ... import ...`, including relative and nested) or literal dynamic (`importlib.import_module` / `__import__`) imports reference a `test_*` or `*_test` module under `tests/`. |
| TC-49-02 | 49.3 | Isolation checker detects synthetic cross-test imports and ignores false positives | Flags `import tests.unit.test_alpha`, `from tests.unit.test_beta import helper`, `from .test_gamma import helper`, `from . import test_delta`, nested imports, and literal dynamic calls; ignores third-party `test_*` packages and `tests.helpers` symbols. |
| TC-49-03 | 49.1 | `tests.helpers.evaluation` helper parity | `run()` produces a valid Sprint 41 record; `run(profile=..., clock=...)` produces a profiled record; `reseal`, `adapter_dir`, `snapshot`, `report`, and `compare` work identically to originals. |
| TC-49-04 | 49.1 | `tests.helpers.training.create_sample` parity | Produces a verified `CandidateSample` with expected provenance, evidence, and lineage hash. |
| TC-49-05 | 49.2 | Full non-hardware regression suite (`pytest -m "not hardware"`) | All existing tests pass with zero regressions. |
