"""`nova learning`: show, give or withdraw consent for the opt-in learning loop (Sprint 43)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from nova.scheduler.learning_gate import MAX_GRANT, ConsentStore, CycleLedger
from nova.training.candidate_collector import EligibleSource

DEFAULT_CONSENT = "config/learning_consent.json"
DEFAULT_LEDGER = "models/learning/ledger.jsonl"


def add_learning_parser(subparsers: Any) -> None:
    learning = subparsers.add_parser("learning", help="Opt-in learning loop consent and audit")
    sub = learning.add_subparsers(dest="learning_action", help="Learning action")

    status = sub.add_parser("status", help="Show consent and recent cycles (read-only)")
    status.add_argument("--consent-path", default=DEFAULT_CONSENT)
    status.add_argument("--ledger-path", default=DEFAULT_LEDGER)
    status.add_argument("--json", action="store_true")

    enable = sub.add_parser("enable", help="Allow the learning loop for a limited time")
    enable.add_argument("--by", required=True, help="Name of the person giving consent")
    enable.add_argument("--days", type=float, default=1.0, help=f"How long, at most {MAX_GRANT.days} days")
    enable.add_argument("--sources", nargs="+", required=True, choices=[s.value for s in EligibleSource],
                        help="Sample sources the loop may learn from")
    enable.add_argument("--allow-synthetic", action="store_true", help="Also allow synthetic samples")
    enable.add_argument("--max-cycles-per-day", type=int, default=1)
    enable.add_argument("--consent-path", default=DEFAULT_CONSENT)
    enable.add_argument("--yes", action="store_true", help="Skip the confirmation question")

    disable = sub.add_parser("disable", help="Withdraw consent; running training stops at its next step")
    disable.add_argument("--consent-path", default=DEFAULT_CONSENT)

    audit = sub.add_parser("audit", help="Read-only audit of consent history, attempts, lineage, and evidence")
    audit.add_argument("--consent-path", default=DEFAULT_CONSENT)
    audit.add_argument("--ledger-path", default=DEFAULT_LEDGER)
    audit.add_argument("--candidates-dir", default="models/candidates")
    audit.add_argument("--registry-dir", default="models/registry")
    audit.add_argument("--dataset-dir", help="Frozen Sprint 38 export; re-verifies evaluation record scores")
    audit.add_argument("--json", action="store_true")


def run_learning_command(args: argparse.Namespace) -> int:
    action = getattr(args, "learning_action", None)
    if action == "status":
        store = ConsentStore(args.consent_path)
        consent, problem = store.check()
        recent = [e for e in CycleLedger(args.ledger_path).entries() if e.get("type") == "outcome"][-5:]
        data = {"enabled": consent is not None, "reason": problem,
                "consent": consent.model_dump(mode="json") if consent else None, "recent_cycles": recent}
        if args.json:
            print(json.dumps(data, indent=2))
        elif consent is None:
            print(f"[OFF] {problem}")
        else:
            print(f"[ON] Consent {consent.consent_id[:8]} v{consent.version} by {consent.granted_by}, "
                  f"until {consent.expires_at_utc.isoformat()}; sources: "
                  f"{', '.join(s.value for s in consent.allowed_sources)}; "
                  f"{consent.max_cycles_per_day} cycle(s) per 24 hours.")
        for entry in recent if not args.json else []:
            print(f"  {entry.get('at_utc')} {entry.get('state')} candidate={entry.get('candidate_id')} "
                  f"registered={entry.get('registered')}")
        return 0
    if action == "enable":
        if not 0 < args.days <= MAX_GRANT.days:
            print(f"[ERROR] --days must be more than 0 and at most {MAX_GRANT.days}.", file=sys.stderr)
            return 1
        if not 1 <= args.max_cycles_per_day <= 24:
            print("[ERROR] --max-cycles-per-day must be between 1 and 24.", file=sys.stderr)
            return 1
        summary = (f"Allow idle learning for {args.days:g} day(s), consent by {args.by}, from: "
                   f"{', '.join(args.sources)}{' plus synthetic samples' if args.allow_synthetic else ''}; "
                   f"at most {args.max_cycles_per_day} cycle(s) per 24 hours. Candidates are registered, "
                   "never promoted.")
        print(summary)
        if not args.yes:
            try:
                answer = input("Type yes to enable: ")
            except EOFError:
                answer = ""
            if answer.strip().lower() != "yes":
                print("[ABORTED] Consent not given.")
                return 1
        consent = ConsentStore(args.consent_path).grant(
            args.by, args.days, [EligibleSource(s) for s in args.sources],
            allow_synthetic=args.allow_synthetic, max_cycles_per_day=args.max_cycles_per_day,
        )
        print(f"[OK] Learning enabled until {consent.expires_at_utc.isoformat()} (consent {consent.consent_id[:8]}).")
        return 0
    if action == "disable":
        revoked = ConsentStore(args.consent_path).revoke()
        print("[OK] Learning disabled." if revoked else "[OK] Learning was already off.")
        return 0
    if action == "audit":
        from nova.learning_audit import build_learning_audit, format_learning_audit

        report = build_learning_audit(
            consent_path=args.consent_path,
            ledger_path=args.ledger_path,
            candidates_dir=args.candidates_dir,
            registry_dir=args.registry_dir,
            dataset_dir=args.dataset_dir,
        )
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(format_learning_audit(report))
        return 1 if report["issues"] else 0
    print("Please specify a learning action: status, enable, disable or audit", file=sys.stderr)
    return 1
