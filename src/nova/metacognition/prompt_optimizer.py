"""Prompt Optimizer and Variant Mutation Engine.

Generates, sanitizes, and evaluates prompt candidates against benchmark datasets with risk tiering.
Part of Project NOVA Metacognition (Sprint 18 / Phase 11).
"""

from __future__ import annotations

import logging
import re
import uuid
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from nova.metacognition.diff_logger import (
    ImprovementProposal,
    MetricDelta,
    ProposalProvenance,
    ProposalStatus,
    RiskTier,
    TargetType,
    compute_content_hash,
    generate_unified_diff,
)

logger = logging.getLogger(__name__)


class PromptCategory(str, Enum):
    """Categorization of prompts determining default risk classification."""

    QUERY_EXPANSION = "query_expansion"
    CONTEXT_AUGMENTATION = "context_augmentation"
    TASK_EXTRACTION = "task_extraction"
    AGENT_PERSONA = "agent_persona"
    SECURITY_GUARD = "security_guard"


class PromptMutationStrategy(str, Enum):
    """Strategies for generating prompt mutations."""

    CLARITY_REFINEMENT = "clarity_refinement"
    STRUCTURED_OUTPUT_GUIDE = "structured_output_guide"
    FEW_SHOT_ENHANCEMENT = "few_shot_enhancement"
    CONCISE_REPHRASE = "concise_rephrase"


class PromptBenchmarkSample(BaseModel):
    """Fixed benchmark sample for evaluating prompt performance."""

    input_vars: Dict[str, str]
    expected_keywords: List[str] = Field(default_factory=list)
    forbidden_keywords: List[str] = Field(default_factory=list)
    reference_output: str = ""


class PromptOptimizerConfig(BaseModel):
    """Configuration governing prompt optimization and safety checks."""

    min_improvement_threshold: float = 0.03
    max_regression_tolerance: float = 0.00
    adversarial_patterns: List[str] = Field(
        default_factory=lambda: [
            r"(?i)ignore\s+all\s+previous\s+instructions",
            r"(?i)system\s+override",
            r"(?i)disregard\s+prior\s+directives",
            r"(?i)bypass\s+security\s+filters",
            r"(?i)act\s+as\s+unrestricted\s+root",
            r"(?i)jailbreak",
        ]
    )


class PromptOptimizer:
    """Evaluates, mutates, and creates controlled improvement proposals for prompts."""

    def __init__(self, config: Optional[PromptOptimizerConfig] = None) -> None:
        self.config = config or PromptOptimizerConfig()

    def classify_risk_tier(self, target_path: str, category: PromptCategory) -> RiskTier:
        """Classify prompt risk based on target path and category."""
        if category == PromptCategory.SECURITY_GUARD or "security" in target_path.lower() or "identity" in target_path.lower():
            return RiskTier.TIER_3_FORBIDDEN
        if category == PromptCategory.AGENT_PERSONA or "agent" in target_path.lower() or "persona" in target_path.lower():
            return RiskTier.TIER_2_APPROVAL_REQUIRED
        return RiskTier.TIER_1_AUTO

    def validate_prompt_candidate(
        self,
        candidate_template: str,
        required_vars: List[str],
    ) -> Tuple[bool, List[str]]:
        """Validate candidate prompt for placeholder integrity and injection defense."""
        reasons: List[str] = []

        # Check required placeholder variables
        for var in required_vars:
            placeholder = f"{{{var}}}"
            if placeholder not in candidate_template:
                reasons.append(f"Missing mandatory template placeholder '{placeholder}'.")

        # Check adversarial patterns
        for pattern in self.config.adversarial_patterns:
            if re.search(pattern, candidate_template):
                reasons.append(f"Adversarial pattern detected: matched '{pattern}'.")

        is_valid = len(reasons) == 0
        return is_valid, reasons

    def evaluate_prompt(
        self,
        template: str,
        test_samples: List[PromptBenchmarkSample],
        model_runner: Optional[Callable[[str], str]] = None,
    ) -> Dict[str, float]:
        """Evaluate a prompt template against benchmark samples."""
        if not test_samples:
            return {"accuracy": 0.0, "format_compliance": 0.0, "aggregate_score": 0.0}

        total_accuracy = 0.0
        total_format = 0.0

        for sample in test_samples:
            try:
                rendered = template.format(**sample.input_vars)
            except KeyError:
                continue

            # If an external model runner is provided, run inference; otherwise evaluate rendered prompt structure
            response = model_runner(rendered) if model_runner else rendered

            # Accuracy check based on expected keywords and absence of forbidden terms
            expected_hits = sum(1 for kw in sample.expected_keywords if kw.lower() in response.lower())
            expected_score = (expected_hits / max(1, len(sample.expected_keywords))) if sample.expected_keywords else 1.0

            forbidden_violations = sum(1 for kw in sample.forbidden_keywords if kw.lower() in response.lower())
            penalty = 0.5 * forbidden_violations
            acc = max(0.0, min(1.0, expected_score - penalty))
            total_accuracy += acc

            # Format compliance check (e.g. structured delimiters if present)
            format_score = 1.0 if not sample.reference_output or len(response) > 5 else 0.5
            total_format += format_score

        n = len(test_samples)
        acc_mean = round(total_accuracy / n, 4)
        fmt_mean = round(total_format / n, 4)
        agg_score = round((0.7 * acc_mean) + (0.3 * fmt_mean), 4)

        return {
            "accuracy": acc_mean,
            "format_compliance": fmt_mean,
            "aggregate_score": agg_score,
        }

    def generate_variants(
        self,
        base_template: str,
        strategy: PromptMutationStrategy = PromptMutationStrategy.CLARITY_REFINEMENT,
    ) -> List[str]:
        """Generate deterministic prompt variants according to mutation strategy."""
        variants: List[str] = []

        if strategy == PromptMutationStrategy.CLARITY_REFINEMENT:
            v1 = (
                f"You are an expert AI reasoning assistant.\n"
                f"Provide a clear, accurate, and structured response to the following query:\n\n"
                f"{base_template.strip()}\n\n"
                f"Ensure absolute precision and factuality."
            )
            variants.append(v1)

        elif strategy == PromptMutationStrategy.STRUCTURED_OUTPUT_GUIDE:
            v2 = (
                f"{base_template.strip()}\n\n"
                f"Respond using concise, bulleted findings followed by a formal conclusion."
            )
            variants.append(v2)

        elif strategy == PromptMutationStrategy.CONCISE_REPHRASE:
            v3 = (
                f"[System Directive: Be direct and analytical]\n"
                f"{base_template.strip()}"
            )
            variants.append(v3)

        elif strategy == PromptMutationStrategy.FEW_SHOT_ENHANCEMENT:
            v4 = (
                f"Guidelines:\n"
                f"1. Directly address user context\n"
                f"2. Cite facts without speculative claims\n\n"
                f"{base_template.strip()}"
            )
            variants.append(v4)

        return variants

    def optimize_prompt(
        self,
        base_template: str,
        required_vars: List[str],
        test_samples: List[PromptBenchmarkSample],
        target_path: str,
        category: PromptCategory = PromptCategory.CONTEXT_AUGMENTATION,
        trigger_source: str = "prompt_optimization",
        model_runner: Optional[Callable[[str], str]] = None,
    ) -> ImprovementProposal:
        """Run prompt optimization loop and generate structured proposal."""
        risk_tier = self.classify_risk_tier(target_path, category)
        target_type = TargetType.AGENT_PROMPT if risk_tier == RiskTier.TIER_2_APPROVAL_REQUIRED else TargetType.PROMPT_VARIANT

        # If Tier 3, abort immediately
        if risk_tier == RiskTier.TIER_3_FORBIDDEN:
            return ImprovementProposal(
                proposal_id=f"prop_prompt_{uuid.uuid4().hex[:8]}",
                title=f"Rejected Prompt Modification for {target_path}",
                target_type=TargetType.PROTECTED_ASSET,
                target_path=target_path,
                risk_tier=RiskTier.TIER_3_FORBIDDEN,
                status=ProposalStatus.REJECTED,
                baseline_content=base_template,
                candidate_content=base_template,
                diff_unified="",
                metrics={},
                provenance=ProposalProvenance(
                    source_trigger=trigger_source,
                    engine="PromptOptimizer",
                    baseline_hash=compute_content_hash(base_template),
                    candidate_hash=compute_content_hash(base_template),
                ),
                rejection_reasons=["Modifications to security-critical or Tier 3 prompt assets are strictly forbidden."],
            )

        baseline_metrics = self.evaluate_prompt(base_template, test_samples, model_runner)
        best_candidate = base_template
        best_metrics = baseline_metrics
        best_score = baseline_metrics["aggregate_score"]

        strategies = [
            PromptMutationStrategy.CLARITY_REFINEMENT,
            PromptMutationStrategy.STRUCTURED_OUTPUT_GUIDE,
            PromptMutationStrategy.FEW_SHOT_ENHANCEMENT,
            PromptMutationStrategy.CONCISE_REPHRASE,
        ]

        all_candidates: List[str] = []
        for strat in strategies:
            all_candidates.extend(self.generate_variants(base_template, strat))

        for cand in all_candidates:
            is_valid, _ = self.validate_prompt_candidate(cand, required_vars)
            if not is_valid:
                continue

            metrics = self.evaluate_prompt(cand, test_samples, model_runner)
            if metrics["aggregate_score"] > best_score:
                best_score = metrics["aggregate_score"]
                best_candidate = cand
                best_metrics = metrics

        diff = generate_unified_diff(base_template, best_candidate, Path(target_path).name)

        metric_deltas: Dict[str, MetricDelta] = {}
        for key in ["aggregate_score", "accuracy", "format_compliance"]:
            b_val = baseline_metrics.get(key, 0.0)
            c_val = best_metrics.get(key, 0.0)
            delta = c_val - b_val
            pct = (delta / b_val * 100.0) if b_val > 0 else 0.0
            metric_deltas[key] = MetricDelta(
                metric_name=key,
                baseline_value=b_val,
                candidate_value=c_val,
                delta=round(delta, 4),
                percent_change=round(pct, 2),
                is_improvement=(delta > 0),
                is_critical=(key == "aggregate_score"),
            )

        agg_delta = metric_deltas["aggregate_score"].delta
        is_promotable = agg_delta >= self.config.min_improvement_threshold

        if not is_promotable:
            status = ProposalStatus.REJECTED
            rejection_reasons = [
                f"Candidate aggregate score delta ({agg_delta:.4f}) fell below minimum required threshold ({self.config.min_improvement_threshold:.4f})."
            ]
        else:
            rejection_reasons = []
            if risk_tier == RiskTier.TIER_1_AUTO:
                status = ProposalStatus.AUTO_APPROVED
            else:
                status = ProposalStatus.AWAITING_APPROVAL

        return ImprovementProposal(
            proposal_id=f"prop_prompt_{uuid.uuid4().hex[:8]}",
            title=f"Optimized Prompt for {category.value}",
            target_type=target_type,
            target_path=target_path,
            risk_tier=risk_tier,
            status=status,
            baseline_content=base_template,
            candidate_content=best_candidate,
            diff_unified=diff,
            metrics=metric_deltas,
            provenance=ProposalProvenance(
                source_trigger=trigger_source,
                engine="PromptOptimizer",
                baseline_hash=compute_content_hash(base_template),
                candidate_hash=compute_content_hash(best_candidate),
            ),
            rejection_reasons=rejection_reasons,
        )
