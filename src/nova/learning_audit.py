"""Sprint 52: strictly read-only audit of NOVA's learning consent, activity, lineage, and evidence.

Never creates directories, modifies files, takes locks, or instantiates mutating registry classes.
Never echoes raw file contents, ``granted_by`` text, or malformed JSONL line payloads.
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from nova.doctor_check import _aware_iso_timestamp, _strict_json_loads, _valid_ledger_entry

SCHEMA = "nova.learning_audit/1"
CAP_WINDOW = datetime.timedelta(hours=24)
_RUN_ID_RE = re.compile(r"^[0-9a-f]{24}$")
_HISTORY_EVENTS = {"granted", "revoked"}


def _issue(issues: List[Dict[str, str]], area: str, detail: str) -> None:
    issues.append({"area": area, "detail": detail})


def _bad_lines_msg(label: str, bad: List[int]) -> str:
    shown = ", ".join(str(n) for n in bad[:5]) + (" ..." if len(bad) > 5 else "")
    return f"{len(bad)} unreadable or invalid {label} line(s): {shown}"


def _read_consent(consent_path: Path, now: datetime.datetime, issues: List[Dict[str, str]]) -> Tuple[Dict[str, Any], Optional[Any]]:
    from nova.scheduler.learning_gate import LearningConsent

    state: Dict[str, Any] = {"enabled": False, "status": "off: no consent"}
    if consent_path.parent.is_symlink():
        _issue(issues, "consent", f"consent directory {consent_path.parent} is a symlink")
        return state, None
    if consent_path.is_symlink():
        _issue(issues, "consent", f"consent file {consent_path} is a symlink")
        return state, None
    if not consent_path.exists():
        return state, None
    if not consent_path.is_file():
        _issue(issues, "consent", f"consent path {consent_path} is not a regular file")
        return state, None
    try:
        raw = consent_path.read_text(encoding="utf-8")
        consent = LearningConsent.model_validate(_strict_json_loads(raw))
    except FileNotFoundError:
        return state, None
    except Exception:
        _issue(issues, "consent", "consent file is unreadable or malformed")
        state["status"] = "invalid"
        return state, None

    problem = consent.problem(now)
    if problem in ("consent is longer than the 7-day maximum", "consent has no valid duration"):
        _issue(issues, "consent", f"consent policy violation: {problem}")
    state.update({
        "enabled": problem is None,
        "status": "on" if problem is None else f"off: {problem}",
        "consent_id": consent.consent_id,
        "version": consent.version,
        "granted_at_utc": consent.granted_at_utc.isoformat(),
        "expires_at_utc": consent.expires_at_utc.isoformat(),
        "allowed_sources": [s.value for s in consent.allowed_sources],
        "allow_synthetic": consent.allow_synthetic,
        "max_cycles_per_day": consent.max_cycles_per_day,
        "revoked": consent.revoked,
        "revoked_at_utc": consent.revoked_at_utc.isoformat() if consent.revoked_at_utc else None,
    })
    return state, consent


def _read_consent_history(history_path: Path, issues: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    if history_path.parent.is_symlink():
        _issue(issues, "consent_history", f"consent history directory {history_path.parent} is a symlink")
        return []
    if history_path.is_symlink():
        _issue(issues, "consent_history", f"consent history file {history_path} is a symlink")
        return []
    if not history_path.exists():
        return []
    if not history_path.is_file():
        _issue(issues, "consent_history", f"consent history path {history_path} is not a regular file")
        return []
    try:
        lines = history_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        _issue(issues, "consent_history", f"consent history {history_path} can't be read")
        return []

    events: List[Dict[str, Any]] = []
    bad: List[int] = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            item = _strict_json_loads(line)
        except ValueError:
            bad.append(number)
            continue
        if (
            type(item) is not dict
            or item.get("event") not in _HISTORY_EVENTS
            or not _aware_iso_timestamp(item.get("at_utc"))
            or not isinstance(item.get("consent_id"), str)
            or not item["consent_id"].strip()
            or type(item.get("version")) is not int
            or item["version"] < 1
        ):
            bad.append(number)
            continue
        safe_event = {
            "event": item["event"],
            "at_utc": item["at_utc"],
            "consent_id": item["consent_id"],
            "version": item["version"],
        }
        if item["event"] == "granted":
            for key in ("expires_at_utc", "allowed_sources", "allow_synthetic", "max_cycles_per_day"):
                if key in item:
                    safe_event[key] = item[key]
        events.append(safe_event)
    if bad:
        _issue(issues, "consent_history", _bad_lines_msg("consent history", bad))
    return events


def _read_ledger(ledger_path: Path, issues: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    if ledger_path.parent.is_symlink():
        _issue(issues, "ledger", f"learning ledger directory {ledger_path.parent} is a symlink")
        return []
    if ledger_path.is_symlink():
        _issue(issues, "ledger", f"learning ledger {ledger_path} is a symlink")
        return []
    if not ledger_path.exists():
        return []
    if not ledger_path.is_file():
        _issue(issues, "ledger", f"learning ledger {ledger_path} is not a regular file")
        return []
    try:
        lines = ledger_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        _issue(issues, "ledger", f"learning ledger {ledger_path} can't be read")
        return []

    entries: List[Dict[str, Any]] = []
    bad: List[int] = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            entry = _strict_json_loads(line)
        except ValueError:
            bad.append(number)
            continue
        if not _valid_ledger_entry(entry):
            bad.append(number)
            continue
        entries.append(entry)
    if bad:
        _issue(issues, "ledger", _bad_lines_msg("ledger", bad))
    return entries


def _safe_adapter_digest(candidates_dir: Path, adapter_dir_str: Optional[str]) -> Optional[str]:
    if not isinstance(adapter_dir_str, str) or not adapter_dir_str.strip():
        return None
    from nova.training.model_registry import ArtifactIntegrityError, artifact_sha256

    try:
        root = candidates_dir.resolve(strict=True)
        path = Path(adapter_dir_str)
        if path.is_symlink() or not path.is_dir():
            return None
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(root):
            return None
        return artifact_sha256(resolved)
    except (OSError, RuntimeError, ArtifactIntegrityError):
        return None


def _read_candidates(
    candidates_dir: Path,
    starts_by_candidate: Dict[str, Dict[str, Any]],
    issues: List[Dict[str, str]],
) -> List[Dict[str, Any]]:
    from nova.training.adapter_registry import CandidateMetadata

    if candidates_dir.is_symlink():
        _issue(issues, "candidates", f"candidates directory {candidates_dir} is a symlink")
        return []
    index_file = candidates_dir / "candidate_registry.json"
    if index_file.is_symlink():
        _issue(issues, "candidates", f"candidate registry index {index_file} is a symlink")
        return []
    if not index_file.exists():
        return []
    if not index_file.is_file():
        _issue(issues, "candidates", f"candidate registry index {index_file} is not a regular file")
        return []
    try:
        payload = _strict_json_loads(index_file.read_text(encoding="utf-8"))
        if type(payload) is not dict or type(payload.get("candidates")) is not dict:
            raise ValueError("malformed candidate index")
    except Exception:
        _issue(issues, "candidates", f"candidate registry index {index_file} is unreadable or malformed")
        return []

    items: List[Dict[str, Any]] = []
    for cid in sorted(payload["candidates"]):
        try:
            meta = CandidateMetadata.model_validate(payload["candidates"][cid])
        except Exception:
            _issue(issues, "candidates", f"candidate registry entry is malformed in {index_file}")
            continue
        if meta.candidate_id != cid:
            _issue(issues, "candidates", f"candidate registry key mismatch in {index_file}")
            continue
        digest = _safe_adapter_digest(candidates_dir, meta.adapter_dir)
        start = starts_by_candidate.get(meta.candidate_id)
        lineage = None
        if start is not None:
            lineage = {
                "attempt_id": start["attempt_id"],
                "consent_id": start["consent_id"],
                "consent_version": start["consent_version"],
                "lineage_hashes": list(start["lineage_hashes"]),
                "row_digests_count": len(start["row_digests"]),
                "at_utc": start["at_utc"],
            }
        items.append({
            "candidate_id": meta.candidate_id,
            "status": meta.status.value,
            "base_model_name_or_path": meta.base_model_name_or_path,
            "base_model_revision": meta.base_model_revision,
            "created_at_utc": meta.created_at_utc,
            "total_steps": meta.total_steps,
            "initial_loss": meta.initial_loss,
            "final_loss": meta.final_loss,
            "adapter_sha256": digest,
            "adapter_files": list(meta.adapter_files),
            "lineage": lineage,
        })
    return items


def _read_registry_and_evidence(
    registry_dir: Path,
    dataset_dir: Optional[Path],
    candidates_by_sha: Dict[str, List[str]],
    issues: List[Dict[str, str]],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    from nova.evaluation.run_record import (
        PINNED_SPLITS,
        RunRecordError,
        base_profile,
        load_record,
        record_digest,
        verify_record,
    )
    from nova.training.model_registry import ModelRegistryManifest

    summary: Dict[str, Any] = {"present": False, "active_version": None, "versions_count": 0, "rollback_count": 0}
    if dataset_dir is not None:
        if dataset_dir.is_symlink():
            _issue(issues, "evaluations", f"dataset directory {dataset_dir} is a symlink")
            dataset_dir = None
        elif not dataset_dir.is_dir():
            _issue(issues, "evaluations", f"dataset directory {dataset_dir} is missing or not a directory")
            dataset_dir = None
        else:
            for split_name in PINNED_SPLITS:
                split_file = dataset_dir / f"{split_name}.json"
                if split_file.is_symlink():
                    _issue(issues, "evaluations", f"dataset split file {split_file} is a symlink")
                    dataset_dir = None
                    break

    if registry_dir.is_symlink():
        _issue(issues, "registry", f"registry directory {registry_dir} is a symlink")
        return summary, []

    manifest_file = registry_dir / "registry_manifest.json"
    if manifest_file.is_symlink():
        _issue(issues, "registry", f"registry manifest {manifest_file} is a symlink")
    elif manifest_file.exists():
        if not manifest_file.is_file():
            _issue(issues, "registry", f"registry manifest {manifest_file} is not a regular file")
        else:
            try:
                manifest = ModelRegistryManifest.model_validate(
                    _strict_json_loads(manifest_file.read_text(encoding="utf-8"))
                )
                summary = {
                    "present": True,
                    "active_version": manifest.active_champion_version,
                    "versions_count": len(manifest.versions),
                    "rollback_count": len(manifest.rollback_history),
                }
            except Exception:
                _issue(issues, "registry", f"registry manifest {manifest_file} is unreadable or malformed")

    records_dir = registry_dir / "evaluations"
    if records_dir.is_symlink():
        _issue(issues, "evaluations", f"evaluations directory {records_dir} is a symlink")
        return summary, []
    if not records_dir.exists():
        return summary, []
    if not records_dir.is_dir():
        _issue(issues, "evaluations", f"evaluations path {records_dir} is not a directory")
        return summary, []

    try:
        entries = sorted(records_dir.iterdir())
    except OSError:
        _issue(issues, "evaluations", f"evaluations directory {records_dir} can't be read")
        return summary, []

    evidence: List[Dict[str, Any]] = []
    for path in entries:
        if path.name.endswith(".staging"):
            _issue(issues, "evaluations", f"leftover staging file {path.name}")
            continue
        if path.suffix != ".json" or path.is_symlink() or not path.is_file():
            _issue(issues, "evaluations", f"unexpected entry {path.name} in {records_dir}")
            continue
        try:
            record = load_record(path)
            digest = record_digest(record) if type(record) is dict else None
            run_id = record.get("run_id") if type(record) is dict else None
            if (
                type(record) is not dict
                or not isinstance(run_id, str)
                or not _RUN_ID_RE.fullmatch(run_id)
                or run_id != path.stem
                or record.get("record_sha256") != digest
                or run_id != digest[:24]
            ):
                raise RunRecordError("Stored run record failed its integrity check.")
            profile = base_profile(record.get("base"))
            if dataset_dir is not None:
                verify_record(record, dataset_dir)
        except RunRecordError as exc:
            _issue(issues, "evaluations", f"{path.name}: {exc}")
            continue
        except ValueError:
            _issue(issues, "evaluations", f"{path.name}: failed validation")
            continue

        scores = record.get("scores", {})
        prompts = sum(s["prompts"] for s in scores.values())
        correct = sum(round(s["accuracy"] * s["prompts"]) for s in scores.values())
        families = sum(s["families"] for s in scores.values())
        complete = sum(round(s["complete_groups"] * s["families"]) for s in scores.values())
        adapter_sha = record.get("adapter_sha256")
        evidence.append({
            "run_id": run_id,
            "base_profile": profile,
            "split": record["benchmark"]["split"],
            "adapter_sha256": adapter_sha,
            "device": record["runtime"]["device"],
            "quantization": record["runtime"].get("quantization"),
            "started_utc": record["started_utc"],
            "finished_utc": record["finished_utc"],
            "overall_accuracy": (correct / prompts) if prompts else None,
            "complete_groups": (complete / families) if families else None,
            "scores_reverified": dataset_dir is not None,
            "linked_candidates": list(candidates_by_sha.get(adapter_sha, [])) if adapter_sha else [],
        })
    return summary, evidence


def build_learning_audit(
    consent_path: Union[str, Path] = "config/learning_consent.json",
    ledger_path: Union[str, Path] = "models/learning/ledger.jsonl",
    candidates_dir: Union[str, Path] = "models/candidates",
    registry_dir: Union[str, Path] = "models/registry",
    dataset_dir: Optional[Union[str, Path]] = None,
    now: Optional[datetime.datetime] = None,
) -> Dict[str, Any]:
    """Build a strictly read-only audit report across consent, ledger, candidates, and evaluations."""
    from nova.scheduler.learning_gate import _utc_now

    timestamp = now or _utc_now()
    consent_p = Path(consent_path)
    history_p = consent_p.with_name(consent_p.name + ".history.jsonl")
    ledger_p = Path(ledger_path)
    candidates_p = Path(candidates_dir)
    registry_p = Path(registry_dir)
    dataset_p = Path(dataset_dir) if dataset_dir is not None else None

    issues: List[Dict[str, str]] = []
    consent_state, consent_obj = _read_consent(consent_p, timestamp, issues)
    history = _read_consent_history(history_p, issues)
    entries = _read_ledger(ledger_p, issues)

    claims = [e for e in entries if e["type"] == "claim"]
    starts = [e for e in entries if e["type"] == "training_start"]
    outcomes = [e for e in entries if e["type"] == "outcome"]

    attempts_map: Dict[str, Dict[str, Any]] = {}
    unlinked_outcomes: List[Dict[str, Any]] = []
    ledger_consents_set = set()
    claims_24h_total = 0
    claims_24h_current = 0

    for entry in claims:
        ledger_consents_set.add((entry["consent_id"], entry["consent_version"]))
        at = datetime.datetime.fromisoformat(entry["at_utc"])
        if datetime.timedelta(0) <= (timestamp - at) < CAP_WINDOW:
            claims_24h_total += 1
            if consent_obj is not None and entry["consent_id"] == consent_obj.consent_id:
                claims_24h_current += 1
        attempts_map[entry["attempt_id"]] = {
            "attempt_id": entry["attempt_id"],
            "consent_id": entry["consent_id"],
            "consent_version": entry["consent_version"],
            "claimed_at_utc": entry["at_utc"],
            "training_started_at_utc": None,
            "candidate_id": None,
            "outcome_state": None,
            "registered": None,
            "completed_at_utc": None,
            "reasons": [],
        }

    starts_by_candidate: Dict[str, Dict[str, Any]] = {}
    for entry in starts:
        ledger_consents_set.add((entry["consent_id"], entry["consent_version"]))
        starts_by_candidate.setdefault(entry["candidate_id"], entry)
        slot = attempts_map.setdefault(entry["attempt_id"], {
            "attempt_id": entry["attempt_id"],
            "consent_id": entry["consent_id"],
            "consent_version": entry["consent_version"],
            "claimed_at_utc": None,
            "training_started_at_utc": None,
            "candidate_id": None,
            "outcome_state": None,
            "registered": None,
            "completed_at_utc": None,
            "reasons": [],
        })
        slot["training_started_at_utc"] = entry["at_utc"]
        slot["candidate_id"] = entry["candidate_id"]

    for entry in outcomes:
        if entry.get("consent_id") and entry.get("consent_version") is not None:
            ledger_consents_set.add((entry["consent_id"], entry["consent_version"]))
        aid = entry.get("attempt_id")
        if aid is not None and aid in attempts_map:
            slot = attempts_map[aid]
            slot["outcome_state"] = entry["state"]
            slot["registered"] = entry["registered"]
            slot["completed_at_utc"] = entry["at_utc"]
            slot["candidate_id"] = slot["candidate_id"] or entry.get("candidate_id")
            slot["reasons"] = list(entry["reasons"])
        else:
            unlinked_outcomes.append({
                "cycle_id": entry["cycle_id"],
                "state": entry["state"],
                "registered": entry["registered"],
                "at_utc": entry["at_utc"],
                "reasons": list(entry["reasons"]),
            })

    attempts = sorted(
        attempts_map.values(),
        key=lambda a: a["claimed_at_utc"] or a["training_started_at_utc"] or a["completed_at_utc"] or "",
    )
    ledger_consents = [
        {"consent_id": cid, "version": ver} for cid, ver in sorted(ledger_consents_set)
    ]

    max_per_day = consent_obj.max_cycles_per_day if consent_obj is not None else None
    remaining = max(0, max_per_day - claims_24h_current) if max_per_day is not None else None

    candidates = _read_candidates(candidates_p, starts_by_candidate, issues)
    candidates_by_sha: Dict[str, List[str]] = {}
    for cand in candidates:
        if cand["adapter_sha256"]:
            candidates_by_sha.setdefault(cand["adapter_sha256"], []).append(cand["candidate_id"])

    registry_summary, evaluation_evidence = _read_registry_and_evidence(
        registry_p, dataset_p, candidates_by_sha, issues,
    )

    return {
        "schema": SCHEMA,
        "generated_at_utc": timestamp.isoformat(),
        "consent": {
            **consent_state,
            "history": history,
            "ledger_consents": ledger_consents,
        },
        "activity": {
            "claims_last_24h_current_consent": claims_24h_current,
            "claims_last_24h_total": claims_24h_total,
            "max_cycles_per_day": max_per_day,
            "remaining_cycles_24h": remaining,
            "total_claims": len(claims),
            "total_training_starts": len(starts),
            "total_outcomes": len(outcomes),
        },
        "attempts": attempts,
        "unlinked_outcomes": unlinked_outcomes,
        "candidates": candidates,
        "registry_summary": registry_summary,
        "evaluation_evidence": evaluation_evidence,
        "issues": issues,
    }


def format_learning_audit(report: Dict[str, Any]) -> str:
    consent = report["consent"]
    activity = report["activity"]
    reg = report["registry_summary"]
    lines = [
        "=== NOVA Learning Audit (Read-Only) ===",
        f"Consent: {consent['status']} | history events: {len(consent['history'])} | "
        f"ledger consents: {len(consent['ledger_consents'])}",
        f"Activity (24h): claims={activity['claims_last_24h_current_consent']} "
        f"(total 24h={activity['claims_last_24h_total']}), "
        f"cap={activity['max_cycles_per_day']}, remaining={activity['remaining_cycles_24h']}",
        f"Totals: claims={activity['total_claims']}, training_starts={activity['total_training_starts']}, "
        f"outcomes={activity['total_outcomes']}",
        f"Attempts: {len(report['attempts'])} correlated, {len(report['unlinked_outcomes'])} unlinked outcomes",
        f"Candidates: {len(report['candidates'])} registered",
        f"Registry: present={reg['present']}, active={reg['active_version']}, "
        f"versions={reg['versions_count']}, rollbacks={reg['rollback_count']}",
        f"Evaluation evidence: {len(report['evaluation_evidence'])} record(s)",
    ]
    if report["issues"]:
        lines.append(f"Issues ({len(report['issues'])}):")
        for item in report["issues"]:
            lines.append(f"  [PROBLEM] {item['area']}: {item['detail']}")
    else:
        lines.append("Issues: none")
    return "\n".join(lines)
