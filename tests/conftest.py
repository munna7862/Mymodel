"""Shared fixtures."""

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def heldout_dataset(tmp_path_factory) -> Path:
    """The frozen Sprint 38 benchmark, exported once per session."""
    from experiments.adapter import evidence

    folder = tmp_path_factory.mktemp("heldout") / "evidence"
    evidence.export(folder)
    return folder


@pytest.fixture
def learning_consented(tmp_path: Path, heldout_dataset: Path) -> dict:
    """Scheduler config fields with a valid opt-in consent (Sprint 43), for tests that expect training."""
    from nova.scheduler.learning_gate import ConsentStore
    from nova.training.candidate_collector import EligibleSource

    consent_path = tmp_path / "learning" / "consent.json"
    ConsentStore(consent_path).grant("test operator", 1, list(EligibleSource), max_cycles_per_day=24)
    return {
        "consent_path": str(consent_path),
        "ledger_path": str(tmp_path / "learning" / "ledger.jsonl"),
        "heldout_dataset_dir": str(heldout_dataset),
    }
