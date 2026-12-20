"""`nova doctor`: find and safely clear stale NOVA lock files, and repair the champion pointer (Sprint 44)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List

from nova.locking import clear_if_stale, inspect_lock


def add_doctor_parser(subparsers: Any) -> None:
    doctor = subparsers.add_parser("doctor", help="Diagnose stale locks and interrupted registry changes")
    sub = doctor.add_subparsers(dest="doctor_action", help="Doctor action")
    locks = sub.add_parser("locks", help="Report NOVA lock files; --fix clears only stale ones")
    locks.add_argument("--registry-dir", default="models/registry")
    locks.add_argument("--consent-path", default="config/learning_consent.json")
    locks.add_argument("--ledger-path", default="models/learning/ledger.jsonl")
    locks.add_argument("--fix", action="store_true", help="Remove locks whose owner process is gone")
    locks.add_argument("--json", action="store_true")
    check = sub.add_parser("check", help="Read-only health report; exits 1 if anything needs attention")
    check.add_argument("--registry-dir", default="models/registry")
    check.add_argument("--champion-dir", default="models/champion")
    check.add_argument("--consent-path", default="config/learning_consent.json")
    check.add_argument("--ledger-path", default="models/learning/ledger.jsonl")
    check.add_argument("--dataset-dir", help="Frozen Sprint 38 export; also re-verifies every record's scores")
    check.add_argument("--json", action="store_true")
    pointer = sub.add_parser("repair-pointer", help="Restore the champion pointer from the registry manifest")
    pointer.add_argument("--registry-dir", default="models/registry")
    pointer.add_argument("--champion-dir", default="models/champion")


def _lock_paths(args: argparse.Namespace) -> List[Path]:
    ledger = Path(args.ledger_path)
    consent = Path(args.consent_path)
    return [Path(args.registry_dir) / ".registry.lock", consent.with_name(consent.name + ".lock"),
            ledger.with_name(ledger.name + ".lock"), ledger.with_name(ledger.name + ".running")]


def run_doctor_command(args: argparse.Namespace) -> int:
    action = getattr(args, "doctor_action", None)
    if action == "locks":
        statuses = [clear_if_stale(p) if args.fix else inspect_lock(p) for p in _lock_paths(args)]
        if args.json:
            print(json.dumps([s.as_dict() for s in statuses], indent=2))
        else:
            for s in statuses:
                print(f"[{s.state.upper()}] {s.path}: {s.detail}")
        blocked = [s for s in statuses if s.state in ("stale", "unknown_owner", "unverifiable", "doctor_busy", "in_use")]
        return 1 if blocked else 0
    if action == "check":
        from nova.doctor_check import run_checks
        findings = run_checks(args.registry_dir, args.champion_dir, args.consent_path, args.ledger_path,
                              args.dataset_dir)
        if args.json:
            print(json.dumps([f.as_dict() for f in findings], indent=2))
        else:
            for f in findings:
                print(f"[{f.level.upper()}] {f.area}: {f.detail}")
        return 1 if any(f.level == "problem" for f in findings) else 0
    if action == "repair-pointer":
        from nova.training.model_registry import ModelRegistry, ModelRegistryError
        try:
            pointer = ModelRegistry(registry_dir=args.registry_dir, champion_dir=args.champion_dir,
                                    repair=True).repair_pointer()
        except ModelRegistryError as e:
            print(f"[ERROR] {e}", file=sys.stderr)
            return 1
        print(f"[OK] Active champion pointer: {pointer.active_version if pointer else 'none'}")
        return 0
    print("Please specify a doctor action: locks, check or repair-pointer", file=sys.stderr)
    return 1
