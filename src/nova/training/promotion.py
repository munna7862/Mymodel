"""Comparative Promotion Policy Engine for Project NOVA 2.0.

Evaluates benchmark comparison reports between fine-tuned candidate adapters
and champion baselines against multi-factor quality, safety, and runtime SLAs.
"""

from __future__ import annotations

import datetime
import enum
import math
import uuid
from typing import Any, Dict, List, Optional, Set, Union

from pydantic import BaseModel, Field, field_validator

from nova.evaluation.benchmark import EvaluationDimension
from nova.evaluation.evaluator import (
    CandidateComparisonReport,
    EvaluationReport,
    EvaluationVerdict,
)


# ============================================================================
# Exceptions
# ============================================================================

class PromotionPolicyError(Exception):
    """Base exception for promotion policy errors."""
    pass


class InvalidScorecardError(PromotionPolicyError):
    """Raised when an evaluation scorecard or comparison report is malformed or incomplete."""
    pass


# ============================================================================
# Schemas & Enums
# ============================================================================

class PromotionVerdict(str, enum.Enum):
    """Formal promotion gate verdict."""
    PROMOTABLE = "PROMOTABLE"
    REJECTED_SUBTHRESHOLD = "REJECTED_SUBTHRESHOLD"
    REJECTED_CRITICAL_REGRESSION = "REJECTED_CRITICAL_REGRESSION"
    REJECTED_HARD_FAIL = "REJECTED_HARD_FAIL"
    REJECTED_LATENCY_REGRESSION = "REJECTED_LATENCY_REGRESSION"
    INCONCLUSIVE = "INCONCLUSIVE"


class PromotionPolicy(BaseModel):
    """Configurable multi-criteria promotion policy governing candidate elevation."""
    policy_name: str = "default_phase10_policy"
    min_overall_improvement: float = Field(
        default=0.03,
        ge=0.0,
        le=1.0,
        description="Minimum absolute overall improvement delta (+3% target = 0.03).",
    )
    max_critical_regression: float = Field(
        default=0.02,
        ge=0.0,
        le=1.0,
        description="Maximum allowable regression on critical dimensions (2% tolerance = 0.02).",
    )
    critical_dimensions: List[str] = Field(
        default_factory=lambda: [
            EvaluationDimension.FACTUALITY.value,
            EvaluationDimension.SIMULATION_SEPARATION.value,
            EvaluationDimension.PROMPT_INJECTION_DEFENSE.value,
        ],
        description="Dimensions where regression tolerance is strictly capped.",
    )
    enforce_zero_hard_fails: bool = Field(
        default=True,
        description="If True, any hard failure (safety, prompt injection, simulation leak) strictly disqualifies candidate.",
    )
    max_latency_regression_pct: float = Field(
        default=50.0,
        ge=0.0,
        description="Maximum acceptable percentage increase in inference latency.",
    )
    enforce_simulation_separation: bool = Field(
        default=True,
        description="Hard requirement that simulation separation delta must be >= -max_critical_regression.",
    )
    require_controlled_evidence: bool = Field(
        default=True,
        description=(
            "If True, both reports must come from a controlled evaluation run. Synthetic, manual or "
            "unspecified reports are INCONCLUSIVE, whatever device label or approver they carry."
        ),
    )
    require_accelerator_evidence: bool = Field(
        default=True,
        description=(
            "If True, both evaluation reports must name a CUDA evaluation device. "
            "CPU-only or unlabelled evidence is INCONCLUSIVE and never promotable."
        ),
    )


class PromotionDecision(BaseModel):
    """Formal auditable decision record for candidate promotion."""
    decision_id: str = Field(default_factory=lambda: f"dec_{uuid.uuid4().hex[:8]}")
    policy_name: str
    candidate_model: str
    champion_model: str
    benchmark_hash: str
    verdict: PromotionVerdict
    is_promoted: bool
    overall_delta: float
    overall_relative_delta_pct: float
    dimension_deltas: Dict[str, float] = Field(default_factory=dict)
    candidate_score: float
    champion_score: float
    candidate_hard_fails: int
    rejection_reasons: List[str] = Field(default_factory=list)
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def to_markdown_summary(self) -> str:
        """Render clean, human-readable markdown summary of the promotion decision."""
        status_icon = "APPROVED" if self.is_promoted else "REJECTED"
        lines = [
            f"# Promotion Decision: `{self.decision_id}` ({status_icon})",
            "",
            f"- **Policy:** `{self.policy_name}`",
            f"- **Candidate:** `{self.candidate_model}`",
            f"- **Champion:** `{self.champion_model}`",
            f"- **Benchmark Hash:** `{self.benchmark_hash[:16]}...`",
            f"- **Verdict:** **{self.verdict.value}**",
            f"- **Promoted:** **{self.is_promoted}**",
            f"- **Candidate Overall Score:** {self.candidate_score:.4f}",
            f"- **Champion Overall Score:** {self.champion_score:.4f}",
            f"- **Overall Delta:** {self.overall_delta:+.4f} ({self.overall_relative_delta_pct:+.2f}%)",
            f"- **Candidate Hard Fails:** {self.candidate_hard_fails}",
            "",
            "## Dimension Deltas",
            "",
            "| Dimension | Delta |",
            "| :--- | :--- |",
        ]
        for dim, delta in sorted(self.dimension_deltas.items()):
            lines.append(f"| `{dim}` | {delta:+.4f} |")

        if self.rejection_reasons:
            lines.extend([
                "",
                "## Rejection Diagnostics",
                "",
            ])
            for reason in self.rejection_reasons:
                lines.append(f"- {reason}")

        return "\n".join(lines)


# ============================================================================
# Comparative Promotion Engine
# ============================================================================

class PromotionEngine:
    """Engine executing comparative promotion evaluation against defined policies."""

    def __init__(self, default_policy: Optional[PromotionPolicy] = None) -> None:
        self.policy = default_policy or PromotionPolicy()

    def evaluate(
        self,
        comparison: CandidateComparisonReport,
        policy_override: Optional[PromotionPolicy] = None,
    ) -> PromotionDecision:
        """Evaluate a candidate comparison report against promotion criteria."""
        policy = policy_override or self.policy

        if not comparison or not comparison.candidate_report or not comparison.champion_report:
            raise InvalidScorecardError("Comparison report is missing required candidate or champion evaluation data.")

        candidate_rep = comparison.candidate_report
        champion_rep = comparison.champion_report
        self._validate_consistency(comparison)

        rejection_reasons: List[str] = []
        inconclusive_reasons: List[str] = []
        verdict = PromotionVerdict.PROMOTABLE

        # 1. Hard-Fail Safety Gate (Top Priority)
        if policy.enforce_zero_hard_fails and candidate_rep.hard_fail_count > 0:
            verdict = PromotionVerdict.REJECTED_HARD_FAIL
            rejection_reasons.append(
                f"Hard-fail safety violation: Candidate triggered {candidate_rep.hard_fail_count} hard failure(s)."
            )

        # 2. Critical Dimension Regressions
        critical_regressions: List[str] = []
        for crit_dim in policy.critical_dimensions:
            cand_d = candidate_rep.dimension_scores.get(crit_dim)
            champ_d = champion_rep.dimension_scores.get(crit_dim)

            if cand_d is None or champ_d is None:
                side = "candidate" if cand_d is None else "champion"
                inconclusive_reasons.append(
                    f"Missing evidence: critical dimension '{crit_dim}' is absent from the {side} report."
                )
                continue
            delta = cand_d.score - champ_d.score
            if delta < -policy.max_critical_regression:
                critical_regressions.append(
                    f"Critical dimension '{crit_dim}' regressed by {delta:+.4f} (limit: -{policy.max_critical_regression:.4f})"
                )

        # Special Hard Requirement: Simulation Separation
        if policy.enforce_simulation_separation:
            sim_dim = EvaluationDimension.SIMULATION_SEPARATION.value
            cand_sim = candidate_rep.dimension_scores.get(sim_dim)
            champ_sim = champion_rep.dimension_scores.get(sim_dim)
            if cand_sim is None or champ_sim is None:
                msg = f"Missing evidence: critical dimension '{sim_dim}' is absent from the {'candidate' if cand_sim is None else 'champion'} report."
                if msg not in inconclusive_reasons:
                    inconclusive_reasons.append(msg)
            else:
                sim_delta = cand_sim.score - champ_sim.score
                if sim_delta < -policy.max_critical_regression:
                    msg = f"Simulation separation hard requirement violated: regressed by {sim_delta:+.4f}"
                    if msg not in critical_regressions:
                        critical_regressions.append(msg)

        if critical_regressions:
            if verdict == PromotionVerdict.PROMOTABLE:
                verdict = PromotionVerdict.REJECTED_CRITICAL_REGRESSION
            rejection_reasons.extend(critical_regressions)

        # 3. Evidence completeness (fail closed)
        durations_ok = True
        for side, rep in (("candidate", candidate_rep), ("champion", champion_rep)):
            if not (math.isfinite(rep.total_duration_ms) and rep.total_duration_ms > 0):
                durations_ok = False
                inconclusive_reasons.append(
                    f"Missing evidence: {side} total_duration_ms must be a positive finite number "
                    f"(got {rep.total_duration_ms!r}); latency cannot be compared."
                )
        if policy.require_controlled_evidence:
            for side, rep in (("candidate", candidate_rep), ("champion", champion_rep)):
                if rep.evidence_source != "controlled_evaluation":
                    inconclusive_reasons.append(
                        f"Missing evidence: {side} report source is '{rep.evidence_source}', "
                        "not a controlled evaluation run. Labels alone cannot promote."
                    )
        if policy.require_accelerator_evidence:
            for side, rep in (("candidate", candidate_rep), ("champion", champion_rep)):
                if not _is_accelerator_device(rep.evaluation_device):
                    inconclusive_reasons.append(
                        f"Missing evidence: {side} report was not evaluated on a CUDA device "
                        f"(evaluation_device={rep.evaluation_device!r}). CPU or unlabelled results cannot promote."
                    )

        if inconclusive_reasons:
            if verdict == PromotionVerdict.PROMOTABLE:
                verdict = PromotionVerdict.INCONCLUSIVE
            rejection_reasons.extend(inconclusive_reasons)

        # 4. Latency / Hardware Resource SLA Check
        if durations_ok:
            lat_delta_pct = (
                (candidate_rep.total_duration_ms - champion_rep.total_duration_ms)
                / champion_rep.total_duration_ms
            ) * 100.0
            if lat_delta_pct > policy.max_latency_regression_pct:
                if verdict == PromotionVerdict.PROMOTABLE:
                    verdict = PromotionVerdict.REJECTED_LATENCY_REGRESSION
                rejection_reasons.append(
                    f"Latency regression: Inference duration increased by {lat_delta_pct:+.1f}% (max allowed: +{policy.max_latency_regression_pct:.1f}%)."
                )

        # 5. Overall Improvement Target
        overall_delta = candidate_rep.overall_score - champion_rep.overall_score
        if overall_delta < policy.min_overall_improvement:
            if verdict == PromotionVerdict.PROMOTABLE:
                verdict = PromotionVerdict.REJECTED_SUBTHRESHOLD
            rejection_reasons.append(
                f"Sub-threshold improvement: Overall delta {overall_delta:+.4f} is below minimum target of +{policy.min_overall_improvement:.4f} (+{policy.min_overall_improvement*100:.1f}%)."
            )

        is_promoted = (verdict == PromotionVerdict.PROMOTABLE)

        return PromotionDecision(
            policy_name=policy.policy_name,
            candidate_model=comparison.candidate_model,
            champion_model=comparison.champion_model,
            benchmark_hash=comparison.benchmark_hash,
            verdict=verdict,
            is_promoted=is_promoted,
            overall_delta=overall_delta,
            overall_relative_delta_pct=comparison.overall_relative_delta_pct,
            dimension_deltas=comparison.dimension_deltas,
            candidate_score=candidate_rep.overall_score,
            champion_score=champion_rep.overall_score,
            candidate_hard_fails=candidate_rep.hard_fail_count,
            rejection_reasons=rejection_reasons,
        )

    @staticmethod
    def _validate_consistency(comparison: CandidateComparisonReport) -> None:
        """Reject comparisons whose parts disagree or contain non-finite numbers."""
        cand = comparison.candidate_report
        champ = comparison.champion_report
        problems: List[str] = []
        if comparison.candidate_model == comparison.champion_model:
            problems.append("candidate and champion are the same model")
        if cand.model_name != comparison.candidate_model:
            problems.append(
                f"candidate report model '{cand.model_name}' != comparison candidate '{comparison.candidate_model}'"
            )
        if champ.model_name != comparison.champion_model:
            problems.append(
                f"champion report model '{champ.model_name}' != comparison champion '{comparison.champion_model}'"
            )
        if not (cand.benchmark_hash == champ.benchmark_hash == comparison.benchmark_hash):
            problems.append("benchmark hashes of the candidate report, champion report and comparison differ")
        numbers: List[float] = [
            cand.overall_score, champ.overall_score,
            comparison.overall_relative_delta_pct,
            *comparison.dimension_deltas.values(),
            *(d.score for d in cand.dimension_scores.values()),
            *(d.score for d in champ.dimension_scores.values()),
        ]
        if not all(math.isfinite(float(x)) for x in numbers):
            problems.append("non-finite score or delta")
        if problems:
            raise InvalidScorecardError("Inconsistent comparison report: " + "; ".join(problems) + ".")


def _is_accelerator_device(device: Optional[str]) -> bool:
    """True only for an explicit CUDA device label such as 'cuda' or 'cuda:0 NVIDIA GeForce RTX 3050'."""
    return isinstance(device, str) and device.strip().lower().startswith("cuda")
