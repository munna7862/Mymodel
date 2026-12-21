# Sprint 49 Test Cases Catalog — Shared Test Fixtures & Test Isolation

| ID | Story | Test Case | Expected Result |
| --- | --- | --- | --- |
| TC-49-01 | 49.3 | AST scan of all `test_*.py` files under `tests/` | Zero `import` or `from ... import ...` statements (including relative and nested imports) reference another `test_*` module. |
| TC-49-02 | 49.3 | Isolation checker detects synthetic cross-test imports | Flags `import tests.unit.test_foo`, `from tests.unit.test_foo import bar`, `from .test_foo import bar`, `from . import test_foo`, and imports inside functions. |
| TC-49-03 | 49.1 | `tests.helpers.evaluation` helper parity | `run()` produces a valid Sprint 41 record; `run(profile=..., clock=...)` produces a profiled record; `reseal`, `adapter_dir`, `snapshot`, `report`, and `compare` work identically to originals. |
| TC-49-04 | 49.1 | `tests.helpers.training.create_sample` parity | Produces a verified `CandidateSample` with expected provenance, evidence, and lineage hash. |
| TC-49-05 | 49.2 | Full non-hardware regression suite (`pytest -m "not hardware"`) | All existing tests pass with zero regressions. |
