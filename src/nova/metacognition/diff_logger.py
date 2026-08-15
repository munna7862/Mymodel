"""Controlled Proposal Pipeline, Unified Diff Generator, and Provenance Store.

Part of Project NOVA Metacognition (Sprint 18 / Phase 11).
"""

from __future__ import annotations

import difflib
import hashlib
import json
import logging
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ProposalError(Exception):
    """Base exception for self-improvement proposal operations."""


class ProposalNotFoundError(ProposalError):
    """Raised when a requested proposal is not found."""


class ProposalIntegrityError(ProposalError):
    """Raised when proposal content hash, diff, or structure fails validation."""


class ApprovalRequiredError(ProposalError):
    """Raised when attempting to apply a Tier 2 proposal without human approval."""


class ForbiddenTierModificationError(ProposalError):
    """Raised when attempting to modify Tier 3 protected assets autonomously."""


class InvalidProposalTransitionError(ProposalError):
    """Raised when an illegal proposal lifecycle state transition is attempted."""


class RiskTier(str, Enum):
    """Risk tiers for self-improvement candidates."""

    TIER_1_AUTO = "tier_1_auto"
    TIER_2_APPROVAL_REQUIRED = "tier_2_approval_required"
    TIER_3_FORBIDDEN = "tier_3_forbidden"


class ProposalStatus(str, Enum):
    """Lifecycle statuses of an improvement proposal."""

    PROPOSED = "proposed"
    EVALUATING = "evaluating"
    EVALUATED = "evaluated"
    AWAITING_APPROVAL = "awaiting_approval"
    AUTO_APPROVED = "auto_approved"
    APPLIED = "applied"
    REJECTED = "rejected"
    ROLLED_BACK = "rolled_back"


class TargetType(str, Enum):
    """Target types for self-improvement modifications."""

    RETRIEVAL_WEIGHTS = "retrieval_weights"
    THRESHOLD_PARAM = "threshold_param"
    PROMPT_VARIANT = "prompt_variant"
    AGENT_PROMPT = "agent_prompt"
    HELPER_CODE = "helper_code"
    SYSTEM_CONFIG = "system_config"
    PROTECTED_ASSET = "protected_asset"


class MetricDelta(BaseModel):
    """Metric comparison record between baseline and candidate."""

    metric_name: str
    baseline_value: float
    candidate_value: float
    delta: float
    percent_change: float
    is_improvement: bool
    is_critical: bool = False


class ProposalProvenance(BaseModel):
    """Audit provenance capturing origin, trigger, author, and hashes."""

    source_trigger: str
    source_id: Optional[str] = None
    engine: str
    author: str = "nova_metacognition"
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    baseline_hash: str
    candidate_hash: str


class ImprovementProposal(BaseModel):
    """Complete specification of an improvement proposal with diff and metrics."""

    proposal_id: str
    title: str
    target_type: TargetType
    target_path: str
    risk_tier: RiskTier
    status: ProposalStatus = ProposalStatus.PROPOSED
    baseline_content: str
    candidate_content: str
    diff_unified: str
    metrics: Dict[str, MetricDelta] = Field(default_factory=dict)
    provenance: ProposalProvenance
    rejection_reasons: List[str] = Field(default_factory=list)
    approval_token: Optional[str] = None
    approved_by: Optional[str] = None
    applied_at: Optional[str] = None
    backup_path: Optional[str] = None


def compute_content_hash(content: str) -> str:
    """Compute SHA256 hex digest of string content."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def generate_unified_diff(
    baseline_text: str,
    candidate_text: str,
    filename: str = "target",
) -> str:
    """Generate a standard unified diff between baseline and candidate text."""
    baseline_lines = baseline_text.splitlines(keepends=True)
    candidate_lines = candidate_text.splitlines(keepends=True)
    diff = difflib.unified_diff(
        baseline_lines,
        candidate_lines,
        fromfile=f"a/{filename} (baseline)",
        tofile=f"b/{filename} (candidate)",
        n=3,
    )
    return "".join(diff)


class ProposalStore:
    """Persistent ledger and lifecycle manager for improvement proposals."""

    def __init__(
        self,
        store_dir: Path | str = "data/self_improvement/proposals",
        audit_log_path: Path | str = "data/self_improvement/audit.log",
        backup_dir: Path | str = "data/self_improvement/backups",
        protected_paths: Optional[List[str]] = None,
    ) -> None:
        self.store_dir = Path(store_dir)
        self.audit_log_path = Path(audit_log_path)
        self.backup_dir = Path(backup_dir)
        self.protected_paths = protected_paths or [
            "src/nova/identity/",
            "src/nova/training/promotion.py",
            "src/nova/training/model_registry.py",
            "src/nova/scheduler/interrupt_handler.py",
            "src/nova/scheduler/idle_governor.py",
            "benchmark/",
            "tests/",
            ".env",
            "config/security/",
            ".agents/",
        ]
        self._proposals: Dict[str, ImprovementProposal] = {}
        self._initialize_storage()

    def _initialize_storage(self) -> None:
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        self._load_all_proposals()

    def is_path_protected(self, target_path: str) -> bool:
        """Check whether a target path falls under Tier 3 protected assets."""
        normalized = target_path.replace("\\", "/").strip("/")
        for prot in self.protected_paths:
            prot_norm = prot.replace("\\", "/").strip("/")
            if prot.endswith("/") and (normalized == prot_norm or normalized.startswith(f"{prot_norm}/")):
                return True
            if not prot.endswith("/") and normalized == prot_norm:
                return True
        return False

    def register_proposal(self, proposal: ImprovementProposal) -> ImprovementProposal:
        """Register a new proposal in the store with integrity checks."""
        if self.is_path_protected(proposal.target_path) or proposal.risk_tier == RiskTier.TIER_3_FORBIDDEN:
            proposal.risk_tier = RiskTier.TIER_3_FORBIDDEN
            proposal.status = ProposalStatus.REJECTED
            proposal.rejection_reasons.append("Modification of Tier 3 protected asset is strictly forbidden.")
            self._save_proposal(proposal)
            self._log_audit("PROPOSAL_REJECTED_TIER3", proposal.proposal_id, {
                "target_path": proposal.target_path,
                "reason": "Forbidden Tier 3 asset",
            })
            raise ForbiddenTierModificationError(
                f"Target path '{proposal.target_path}' is protected under Tier 3 and cannot be modified."
            )

        # Validate content hashes
        base_hash = compute_content_hash(proposal.baseline_content)
        cand_hash = compute_content_hash(proposal.candidate_content)
        if base_hash != proposal.provenance.baseline_hash or cand_hash != proposal.provenance.candidate_hash:
            raise ProposalIntegrityError("Proposal provenance content hash mismatch.")

        self._save_proposal(proposal)
        self._log_audit("PROPOSAL_REGISTERED", proposal.proposal_id, {
            "title": proposal.title,
            "target_type": proposal.target_type.value,
            "risk_tier": proposal.risk_tier.value,
            "status": proposal.status.value,
        })
        return proposal

    def get_proposal(self, proposal_id: str) -> Optional[ImprovementProposal]:
        """Retrieve a proposal by ID."""
        return self._proposals.get(proposal_id)

    def list_proposals(
        self,
        status: Optional[ProposalStatus] = None,
        tier: Optional[RiskTier] = None,
        target_type: Optional[TargetType] = None,
    ) -> List[ImprovementProposal]:
        """List proposals matching optional filters."""
        results: List[ImprovementProposal] = []
        for prop in self._proposals.values():
            if status is not None and prop.status != status:
                continue
            if tier is not None and prop.risk_tier != tier:
                continue
            if target_type is not None and prop.target_type != target_type:
                continue
            results.append(prop)
        return sorted(results, key=lambda p: p.provenance.created_at, reverse=True)

    def approve_proposal(
        self,
        proposal_id: str,
        approval_token: str,
        approved_by: str = "human_product_owner",
    ) -> ImprovementProposal:
        """Approve a Tier 2 proposal awaiting approval."""
        proposal = self.get_proposal(proposal_id)
        if not proposal:
            raise ProposalNotFoundError(f"Proposal '{proposal_id}' not found.")

        if proposal.risk_tier == RiskTier.TIER_3_FORBIDDEN:
            raise ForbiddenTierModificationError("Tier 3 assets cannot be approved.")

        if proposal.status not in (ProposalStatus.AWAITING_APPROVAL, ProposalStatus.EVALUATED, ProposalStatus.PROPOSED):
            raise InvalidProposalTransitionError(
                f"Cannot approve proposal in status '{proposal.status.value}'."
            )

        proposal.approval_token = approval_token
        proposal.approved_by = approved_by
        proposal.status = ProposalStatus.AUTO_APPROVED if proposal.risk_tier == RiskTier.TIER_1_AUTO else ProposalStatus.AWAITING_APPROVAL
        # If explicitly approved by authorized persona, mark ready for apply
        self._save_proposal(proposal)
        self._log_audit("PROPOSAL_APPROVED", proposal_id, {
            "approved_by": approved_by,
            "token": approval_token,
        })
        return proposal

    def apply_proposal(
        self,
        proposal_id: str,
        allow_tier1_auto: bool = True,
        base_dir: Optional[Path | str] = None,
    ) -> ImprovementProposal:
        """Apply an approved proposal to its target file atomically."""
        proposal = self.get_proposal(proposal_id)
        if not proposal:
            raise ProposalNotFoundError(f"Proposal '{proposal_id}' not found.")

        if proposal.risk_tier == RiskTier.TIER_3_FORBIDDEN or self.is_path_protected(proposal.target_path):
            raise ForbiddenTierModificationError("Cannot apply proposal modifying Tier 3 asset.")

        if proposal.status == ProposalStatus.REJECTED:
            raise InvalidProposalTransitionError("Cannot apply a rejected proposal.")

        # Check authorization policy
        if proposal.risk_tier == RiskTier.TIER_2_APPROVAL_REQUIRED:
            if not proposal.approval_token or not proposal.approved_by:
                raise ApprovalRequiredError(
                    f"Tier 2 proposal '{proposal_id}' requires explicit human approval before applying."
                )
        elif proposal.risk_tier == RiskTier.TIER_1_AUTO:
            if not allow_tier1_auto and proposal.status != ProposalStatus.AUTO_APPROVED:
                raise ApprovalRequiredError("Tier 1 auto-apply is disabled and proposal is not approved.")

        # Locate target file
        target_path = Path(proposal.target_path)
        if base_dir:
            target_path = Path(base_dir) / proposal.target_path

        # Create backup if file exists
        if target_path.exists():
            backup_filename = f"{proposal.proposal_id}_{target_path.name}.bak"
            backup_file = self.backup_dir / backup_filename
            backup_file.write_text(target_path.read_text(encoding="utf-8"), encoding="utf-8")
            proposal.backup_path = str(backup_file)

        # Atomic write
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_target = target_path.with_suffix(f"{target_path.suffix}.tmp_{proposal.proposal_id}")
        tmp_target.write_text(proposal.candidate_content, encoding="utf-8")
        tmp_target.replace(target_path)

        proposal.status = ProposalStatus.APPLIED
        proposal.applied_at = datetime.now(timezone.utc).isoformat()
        self._save_proposal(proposal)
        self._log_audit("PROPOSAL_APPLIED", proposal_id, {
            "target_path": str(target_path),
            "backup_path": proposal.backup_path,
            "applied_at": proposal.applied_at,
        })
        return proposal

    def rollback_proposal(
        self,
        proposal_id: str,
        base_dir: Optional[Path | str] = None,
    ) -> ImprovementProposal:
        """Rollback an applied proposal by restoring its backup."""
        proposal = self.get_proposal(proposal_id)
        if not proposal:
            raise ProposalNotFoundError(f"Proposal '{proposal_id}' not found.")

        if proposal.status != ProposalStatus.APPLIED:
            raise InvalidProposalTransitionError(
                f"Cannot rollback proposal in status '{proposal.status.value}' (must be 'applied')."
            )

        if not proposal.backup_path or not Path(proposal.backup_path).exists():
            raise ProposalError(f"No backup artifact available to rollback proposal '{proposal_id}'.")

        target_path = Path(proposal.target_path)
        if base_dir:
            target_path = Path(base_dir) / proposal.target_path

        backup_content = Path(proposal.backup_path).read_text(encoding="utf-8")
        target_path.write_text(backup_content, encoding="utf-8")

        proposal.status = ProposalStatus.ROLLED_BACK
        self._save_proposal(proposal)
        self._log_audit("PROPOSAL_ROLLED_BACK", proposal_id, {
            "target_path": str(target_path),
            "restored_from": proposal.backup_path,
        })
        return proposal

    def reject_proposal(self, proposal_id: str, reason: str) -> ImprovementProposal:
        """Reject an improvement proposal with a documented rationale."""
        proposal = self.get_proposal(proposal_id)
        if not proposal:
            raise ProposalNotFoundError(f"Proposal '{proposal_id}' not found.")

        proposal.status = ProposalStatus.REJECTED
        proposal.rejection_reasons.append(reason)
        self._save_proposal(proposal)
        self._log_audit("PROPOSAL_REJECTED", proposal_id, {"reason": reason})
        return proposal

    def _save_proposal(self, proposal: ImprovementProposal) -> None:
        self._proposals[proposal.proposal_id] = proposal
        file_path = self.store_dir / f"{proposal.proposal_id}.json"
        tmp_path = file_path.with_suffix(".tmp")
        tmp_path.write_text(
            proposal.model_dump_json(indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(file_path)

    def _load_all_proposals(self) -> None:
        if not self.store_dir.exists():
            return
        for file in self.store_dir.glob("*.json"):
            try:
                content = file.read_text(encoding="utf-8")
                proposal = ImprovementProposal.model_validate_json(content)
                self._proposals[proposal.proposal_id] = proposal
            except Exception as err:
                logger.warning("Failed to load proposal file %s: %s", file, err)

    def _log_audit(self, event_type: str, proposal_id: str, details: Dict[str, Any]) -> None:
        log_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_type": event_type,
            "proposal_id": proposal_id,
            "details": details,
        }
        with open(self.audit_log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry) + "\n")
