# Sprint 49 — Consolidate Shared Test Fixtures & Eliminate Cross-Test-Module Imports

## Context & Problem Statement

Several unit and integration tests import helper functions and constants directly from other `test_*.py` modules:

- `tests/integration/test_sprint_47_dry_run.py` → `test_sprint_41_independent_evaluation`, `test_sprint_42_promotion_controls`, `test_training_scheduler`
- `tests/unit/test_sprint_41_independent_evaluation.py` → `test_sprint_42_promotion_controls`
- `tests/unit/test_sprint_43_opt_in_learning.py` → `test_training_scheduler`
- `tests/unit/test_sprint_45_replay.py` → `test_sprint_41_independent_evaluation`

Unmerged draft branches (Sprints 48 and 50) also imported directly from `test_sprint_41_independent_evaluation` and `test_sprint_46_base_profiles`. Consolidating these helpers first removes fragile coupling between test modules and prevents rewriting upcoming sprint tests twice.

## Goal

Move shared evaluation, promotion, and training test helpers into a dedicated `tests/helpers/` package, refactor all dependent test modules to import exclusively from `tests.helpers.*`, and add an AST-based isolation guard ensuring no `test_*.py` module imports another `test_*.py` module.

## User Stories & Acceptance Criteria

### Story 49.1 — Shared test helper package (`tests/helpers/`)
- Create `tests/helpers/__init__.py`, `tests/helpers/evaluation.py`, and `tests/helpers/training.py`.
- Preserve exact default semantics of Sprint 41 (`GPU`, `ROWS`, `BY_PROMPT`, `TOKENS`, `oracle`, `always_a`, `ticking_clock`, `run`, `reseal`, `adapter_dir`), Sprint 46 (`FAKE_FILES`, `FAKE`, `snapshot`), Sprint 42 (`PROMO_GPU`, `PROMO_BENCH`, `CRITICAL_DIMENSIONS`, `report`, `compare`), and training (`create_sample`).
- Support optional `profile` and `clock` keyword arguments on `run()` for reuse by upcoming Sprint 48 and Sprint 50 tests.

### Story 49.2 — Eliminate cross-test-module imports
- Update `test_sprint_41_independent_evaluation.py`, `test_sprint_42_promotion_controls.py`, `test_sprint_43_opt_in_learning.py`, `test_sprint_45_replay.py`, `test_sprint_46_base_profiles.py`, `test_sprint_47_dry_run.py`, and `test_training_scheduler.py` to import shared helpers from `tests.helpers.*`.
- Keep all existing test functions and assertions unchanged.

### Story 49.3 — Automated AST test isolation guard
- Add `tests/unit/test_sprint_49_test_isolation.py` parsing every `test_*.py` under `tests/`.
- Detect `import` and `from ... import ...` statements (including relative imports and imports inside function bodies) targeting any `test_*` module.
- Add sanity tests verifying `tests.helpers.evaluation` and `tests.helpers.training` produce valid fixtures.

## Non-Goals
- No production code changes under `src/` or `experiments/`.
- No changes to `pytest.ini`, `pyproject.toml`, or test assertions.
