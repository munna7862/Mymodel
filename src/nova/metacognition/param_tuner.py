"""Parameter Tuner and Retrieval Configuration Optimizer.

Evaluates and tunes non-critical hyperparameters and retrieval weights against fixed fixtures.
Part of Project NOVA Metacognition (Sprint 18 / Phase 11).
"""

from __future__ import annotations

import logging
import math
import uuid
from typing import Any, Dict, List, Optional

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


class ParameterBounds(BaseModel):
    """Specification of allowable bounds for a tunable parameter."""

    name: str
    min_value: float
    max_value: float
    default_value: float
    step: float = 0.05

    def clamp(self, value: float) -> float:
        """Clamp value to strictly bounded min/max range."""
        return max(self.min_value, min(self.max_value, value))

    def validate_value(self, value: float) -> bool:
        """Return True if value falls within allowable bounds."""
        return self.min_value <= value <= self.max_value


class RetrievalWeights(BaseModel):
    """Normalized retrieval weighting configuration."""

    vector_weight: float = 0.50
    bm25_weight: float = 0.30
    recency_weight: float = 0.10
    exact_match_weight: float = 0.10

    def to_yaml_string(self) -> str:
        """Render weights as formatted YAML string."""
        return (
            f"retrieval_weights:\n"
            f"  vector_weight: {self.vector_weight:.3f}\n"
            f"  bm25_weight: {self.bm25_weight:.3f}\n"
            f"  recency_weight: {self.recency_weight:.3f}\n"
            f"  exact_match_weight: {self.exact_match_weight:.3f}\n"
        )

    def normalized(self) -> RetrievalWeights:
        """Return weights normalized to sum to 1.0."""
        total = self.vector_weight + self.bm25_weight + self.recency_weight + self.exact_match_weight
        if total <= 0.0:
            return RetrievalWeights(
                vector_weight=0.25,
                bm25_weight=0.25,
                recency_weight=0.25,
                exact_match_weight=0.25,
            )
        return RetrievalWeights(
            vector_weight=self.vector_weight / total,
            bm25_weight=self.bm25_weight / total,
            recency_weight=self.recency_weight / total,
            exact_match_weight=self.exact_match_weight / total,
        )


class RetrievalDoc(BaseModel):
    """Document representation in retrieval test fixtures."""

    doc_id: str
    text: str
    similarity_score: float = 0.0
    bm25_score: float = 0.0
    recency_score: float = 0.0
    exact_match_score: float = 0.0


class RetrievalQueryFixture(BaseModel):
    """Fixed evaluation fixture with candidate documents and ground truth relevance."""

    query: str
    relevant_doc_ids: List[str]
    candidate_docs: List[RetrievalDoc]


class RetrievalBenchmarkDataset(BaseModel):
    """Collection of fixed evaluation fixtures for reproducible benchmark scoring."""

    fixtures: List[RetrievalQueryFixture] = Field(default_factory=list)


class ParamTunerConfig(BaseModel):
    """Configuration governing parameter tuning runs."""

    min_improvement_threshold: float = 0.03
    max_regression_tolerance: float = 0.00
    target_config_path: str = "config/retrieval.yaml"
    bounds: Dict[str, ParameterBounds] = Field(
        default_factory=lambda: {
            "vector_weight": ParameterBounds(name="vector_weight", min_value=0.05, max_value=0.90, default_value=0.50),
            "bm25_weight": ParameterBounds(name="bm25_weight", min_value=0.05, max_value=0.90, default_value=0.30),
            "recency_weight": ParameterBounds(name="recency_weight", min_value=0.00, max_value=0.50, default_value=0.10),
            "exact_match_weight": ParameterBounds(name="exact_match_weight", min_value=0.00, max_value=0.50, default_value=0.10),
        }
    )


class ParamTuner:
    """Tuner evaluating parameter candidates against fixed benchmark fixtures."""

    def __init__(self, config: Optional[ParamTunerConfig] = None) -> None:
        self.config = config or ParamTunerConfig()

    def evaluate_weights(
        self,
        weights: RetrievalWeights,
        dataset: RetrievalBenchmarkDataset,
        top_k: int = 3,
    ) -> Dict[str, float]:
        """Evaluate retrieval weights against fixed benchmark fixtures using MRR and Precision@K."""
        if not dataset.fixtures:
            return {"mean_reciprocal_rank": 0.0, "precision_at_k": 0.0, "aggregate_score": 0.0}

        norm_weights = weights.normalized()
        mrr_total = 0.0
        prec_total = 0.0

        for fix in dataset.fixtures:
            scored_docs: List[tuple[RetrievalDoc, float]] = []
            for doc in fix.candidate_docs:
                composite_score = (
                    norm_weights.vector_weight * doc.similarity_score
                    + norm_weights.bm25_weight * doc.bm25_score
                    + norm_weights.recency_weight * doc.recency_score
                    + norm_weights.exact_match_weight * doc.exact_match_score
                )
                scored_docs.append((doc, composite_score))

            # Rank documents descending by composite score
            scored_docs.sort(key=lambda x: x[1], reverse=True)
            top_ranked = scored_docs[:top_k]

            # Calculate Reciprocal Rank
            rr = 0.0
            for rank_idx, (doc, _) in enumerate(scored_docs, start=1):
                if doc.doc_id in fix.relevant_doc_ids:
                    rr = 1.0 / rank_idx
                    break
            mrr_total += rr

            # Calculate Precision@K
            relevant_in_top_k = sum(
                1 for (doc, _) in top_ranked if doc.doc_id in fix.relevant_doc_ids
            )
            prec_total += relevant_in_top_k / max(1, top_k)

        n = len(dataset.fixtures)
        mrr = mrr_total / n
        p_at_k = prec_total / n
        aggregate = (0.6 * mrr) + (0.4 * p_at_k)

        return {
            "mean_reciprocal_rank": round(mrr, 4),
            "precision_at_k": round(p_at_k, 4),
            "aggregate_score": round(aggregate, 4),
        }

    def generate_candidate_grid(
        self,
        baseline: RetrievalWeights,
        delta: float = 0.10,
    ) -> List[RetrievalWeights]:
        """Generate neighboring weight perturbations strictly adhering to bounds."""
        candidates: List[RetrievalWeights] = []
        shifts = [-delta, 0.0, delta]

        for dv in shifts:
            for db in shifts:
                for dr in shifts:
                    for de in shifts:
                        if dv == db == dr == de == 0.0:
                            continue
                        vw = self.config.bounds["vector_weight"].clamp(baseline.vector_weight + dv)
                        bw = self.config.bounds["bm25_weight"].clamp(baseline.bm25_weight + db)
                        rw = self.config.bounds["recency_weight"].clamp(baseline.recency_weight + dr)
                        ew = self.config.bounds["exact_match_weight"].clamp(baseline.exact_match_weight + de)
                        cand = RetrievalWeights(
                            vector_weight=vw,
                            bm25_weight=bw,
                            recency_weight=rw,
                            exact_match_weight=ew,
                        ).normalized()
                        candidates.append(cand)
        return candidates

    def optimize_retrieval_weights(
        self,
        baseline_weights: RetrievalWeights,
        dataset: RetrievalBenchmarkDataset,
        trigger_source: str = "retrieval_bottleneck",
    ) -> ImprovementProposal:
        """Run tuning loop, select best candidate, and construct an ImprovementProposal."""
        baseline_metrics = self.evaluate_weights(baseline_weights, dataset)
        candidates = self.generate_candidate_grid(baseline_weights)

        best_weights = baseline_weights
        best_metrics = baseline_metrics
        best_aggregate = baseline_metrics["aggregate_score"]

        for cand in candidates:
            cand_metrics = self.evaluate_weights(cand, dataset)
            if cand_metrics["aggregate_score"] > best_aggregate:
                best_aggregate = cand_metrics["aggregate_score"]
                best_weights = cand
                best_metrics = cand_metrics

        baseline_text = baseline_weights.to_yaml_string()
        candidate_text = best_weights.to_yaml_string()
        diff = generate_unified_diff(baseline_text, candidate_text, "retrieval_weights.yaml")

        metric_deltas: Dict[str, MetricDelta] = {}
        for key in ["aggregate_score", "mean_reciprocal_rank", "precision_at_k"]:
            b_val = baseline_metrics.get(key, 0.0)
            c_val = best_metrics.get(key, 0.0)
            diff_val = c_val - b_val
            pct = (diff_val / b_val * 100.0) if b_val > 0 else 0.0
            metric_deltas[key] = MetricDelta(
                metric_name=key,
                baseline_value=b_val,
                candidate_value=c_val,
                delta=round(diff_val, 4),
                percent_change=round(pct, 2),
                is_improvement=(diff_val > 0),
                is_critical=(key == "aggregate_score"),
            )

        agg_delta = metric_deltas["aggregate_score"].delta
        is_promotable = agg_delta >= self.config.min_improvement_threshold

        proposal_id = f"prop_param_{uuid.uuid4().hex[:8]}"
        provenance = ProposalProvenance(
            source_trigger=trigger_source,
            source_id="retrieval_eval_fixtures",
            engine="ParamTuner",
            baseline_hash=compute_content_hash(baseline_text),
            candidate_hash=compute_content_hash(candidate_text),
        )

        status = ProposalStatus.AUTO_APPROVED if is_promotable else ProposalStatus.REJECTED
        rejection_reasons: List[str] = []
        if not is_promotable:
            if agg_delta <= 0:
                rejection_reasons.append("Candidate did not yield any score improvement over baseline.")
            else:
                rejection_reasons.append(
                    f"Candidate improvement ({agg_delta:.4f}) fell below minimum required threshold ({self.config.min_improvement_threshold:.4f})."
                )

        return ImprovementProposal(
            proposal_id=proposal_id,
            title="Optimized Retrieval Weights for Vector & BM25 Ranking",
            target_type=TargetType.RETRIEVAL_WEIGHTS,
            target_path=self.config.target_config_path,
            risk_tier=RiskTier.TIER_1_AUTO,
            status=status,
            baseline_content=baseline_text,
            candidate_content=candidate_text,
            diff_unified=diff,
            metrics=metric_deltas,
            provenance=provenance,
            rejection_reasons=rejection_reasons,
        )
