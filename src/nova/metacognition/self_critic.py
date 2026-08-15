"""Authoritative Self-Critic auditor for Project NOVA's autonomous thought engine.

Evaluates thought candidates and hypotheses for unsupported assumptions,
weak evidence, contradictions, circular reasoning, counterarguments,
and simulation leakage.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Set, Union
from pydantic import BaseModel, ConfigDict, Field, field_validator

from nova.memory.thought_models import ThoughtEvidenceRef


class CritiqueCategory(str, Enum):
    """Taxonomy of cognitive and epistemic issues identified by the critic."""

    UNSUPPORTED_ASSUMPTION = "unsupported_assumption"
    WEAK_EVIDENCE = "weak_evidence"
    CONTRADICTION = "contradiction"
    CIRCULARITY = "circularity"
    SIMULATION_LEAKAGE = "simulation_leakage"
    OVERCONFIDENCE = "overconfidence"
    COUNTERARGUMENT_DEFICIT = "counterargument_deficit"
    UNGROUNDED_PREMISE = "ungrounded_premise"


class CritiqueSeverity(str, Enum):
    """Severity weighting of a detected critique issue."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CritiqueVerdict(str, Enum):
    """Authoritative verdict on the evaluated candidate."""

    ACCEPT = "accept"
    NEEDS_REVISION = "needs_revision"
    REJECT = "reject"


class CritiqueIssue(BaseModel):
    """Discrete epistemic or logical issue identified during audit."""

    category: CritiqueCategory = Field(..., description="Category of the detected issue.")
    severity: CritiqueSeverity = Field(default=CritiqueSeverity.MEDIUM, description="Severity rating.")
    description: str = Field(..., min_length=1, description="Clear, objective description of the flaw.")
    text_excerpt: Optional[str] = Field(default=None, description="Problematic snippet from the candidate text.")
    remediation_suggestion: Optional[str] = Field(
        default=None,
        description="Constructive recommendation to resolve or ground the issue.",
    )
    penalty_weight: float = Field(
        default=0.1,
        ge=0.0,
        le=1.0,
        description="Confidence reduction penalty associated with this issue.",
    )

    model_config = ConfigDict(from_attributes=True)


class EvidenceAssessment(BaseModel):
    """Quantitative and qualitative assessment of supporting evidence."""

    total_refs: int = Field(default=0, ge=0, description="Total evidence references supplied.")
    verified_refs: int = Field(default=0, ge=0, description="Count of verified evidence references.")
    strength_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Aggregate evidence quality score [0.0, 1.0].",
    )
    missing_citations: List[str] = Field(
        default_factory=list,
        description="Factual assertions lacking explicit evidence links.",
    )
    fabricated_risk: bool = Field(
        default=False,
        description="Flag indicating suspicious or unverifiable evidence claims.",
    )
    grounding_notes: str = Field(
        default="",
        description="Factual notes on evidence coverage and grounding.",
    )

    model_config = ConfigDict(from_attributes=True)


class CounterargumentItem(BaseModel):
    """Counter-hypothesis or counter-claim evaluated against the candidate."""

    claim: str = Field(..., min_length=1, description="Primary claim or premise evaluated.")
    counter_claim: str = Field(..., min_length=1, description="Salient counter-argument or antithesis.")
    plausibility_score: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Estimated plausibility of the counter-claim [0.0, 1.0].",
    )
    addressed: bool = Field(
        default=False,
        description="Whether the candidate adequately refutes or accounts for the counter-claim.",
    )

    model_config = ConfigDict(from_attributes=True)


class CritiqueReport(BaseModel):
    """Structured report produced by the Self-Critic auditor."""

    critique_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Unique identifier for this critique session.",
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp when critique was performed.",
    )
    candidate_id: Optional[str] = Field(default=None, description="Optional ID of candidate evaluated.")
    verdict: CritiqueVerdict = Field(..., description="Final critique verdict.")
    initial_confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Pre-critique candidate confidence score.",
    )
    adjusted_confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Post-critique confidence after penalty application.",
    )
    issues: List[CritiqueIssue] = Field(default_factory=list, description="All detected issues.")
    evidence_assessment: EvidenceAssessment = Field(
        default_factory=EvidenceAssessment,
        description="Assessment of supporting evidence.",
    )
    counterarguments: List[CounterargumentItem] = Field(
        default_factory=list,
        description="Identified counterarguments and counter-evidence.",
    )
    circularity_detected: bool = Field(default=False, description="Whether circular reasoning was flagged.")
    simulation_leakage_detected: bool = Field(
        default=False,
        description="Whether unflagged simulation references leaked into factual conclusions.",
    )
    unsupported_assumptions_count: int = Field(
        default=0,
        ge=0,
        description="Count of unsupported assumption issues.",
    )
    critique_summary: str = Field(..., min_length=1, description="Synthesized summary of critique findings.")
    sanitized_notes: str = Field(
        default="",
        description="Clean, sanitized auditor notes (no raw CoT scratchpad tokens).",
    )

    model_config = ConfigDict(from_attributes=True)


class SelfCriticConfig(BaseModel):
    """Configuration thresholds and parameters for Self-Critic evaluation."""

    confidence_rejection_threshold: float = Field(
        default=0.35,
        ge=0.0,
        le=1.0,
        description="Adjusted confidence below which a candidate is strictly REJECTED.",
    )
    confidence_revision_threshold: float = Field(
        default=0.70,
        ge=0.0,
        le=1.0,
        description="Adjusted confidence below which a candidate NEEDS_REVISION.",
    )
    assumption_penalty: float = Field(
        default=0.15,
        ge=0.0,
        le=1.0,
        description="Confidence reduction per unsupported assumption.",
    )
    circularity_penalty: float = Field(
        default=0.40,
        ge=0.0,
        le=1.0,
        description="Confidence reduction for circular reasoning fixtures.",
    )
    contradiction_penalty: float = Field(
        default=0.50,
        ge=0.0,
        le=1.0,
        description="Confidence reduction for direct logical contradictions.",
    )
    simulation_leakage_penalty: float = Field(
        default=0.60,
        ge=0.0,
        le=1.0,
        description="Confidence reduction when simulation claims leak into factual context without tags.",
    )
    weak_evidence_penalty: float = Field(
        default=0.20,
        ge=0.0,
        le=1.0,
        description="Confidence reduction for ungrounded or weak evidence coverage.",
    )
    strict_simulation_boundaries: bool = Field(
        default=True,
        description="Enforce strict isolation of simulation/sandbox premises from durable reality.",
    )
    prevent_invented_verification: bool = Field(
        default=True,
        description="Invariant: Critic must never fabricate citations or synthesize fake verification.",
    )


class SelfCritic:
    """Metacognitive Self-Critic auditor.
    
    Inspects thought candidates, hypotheses, and conclusions for logical fallacies,
    ungrounded premises, circularity, counterarguments, and simulation leakage.
    """

    # Heuristic markers for unsupported universal claims / speculative assumptions
    UNSUPPORTED_ASSUMPTION_PATTERNS = [
        re.compile(r"\b(obviously|clearly|everyone knows|as all users know|undoubtedly|without a doubt|it is certain that all)\b", re.IGNORECASE),
        re.compile(r"\b(all users (love|hate|want|prefer|need)|nobody ever|always happens|impossible to fail)\b", re.IGNORECASE),
        re.compile(r"\b(since we know that [^,.]+ without proof)\b", re.IGNORECASE),
    ]

    # Circular reasoning patterns (conclusion restates premise as reason)
    CIRCULARITY_PATTERNS = [
        re.compile(r"\b(is fast because it is (quick|fast)|is true because it is (correct|true)|valid because it is valid|slow because it is slow)\b", re.IGNORECASE),
        re.compile(r"\b(proves its own|self-proving|circularly defined|by definition true because it is defined as true)\b", re.IGNORECASE),
        re.compile(r"\b(?P<term>[A-Za-z]{4,})\b\s+(?:is\s+)?(?:because\s+(?:it\s+is\s+)?|proves\s+(?:that\s+it\s+is\s+)?)(?P=term)\b", re.IGNORECASE),
        re.compile(r"\b(?P<word1>[A-Za-z]{4,})\b\s+(?:is\s+slow|is\s+fast|is\s+true|is\s+valid)\s+because\s+.*(?P=word1)\b", re.IGNORECASE),
    ]

    # Simulation markers
    SIMULATION_MARKERS = [
        re.compile(r"\b(in sandbox|simulation scenario|simulated environment|mock experiment|synthetic run|hypothetical world)\b", re.IGNORECASE),
        re.compile(r"\b(scenario [A-Za-z0-9_-]+ shows the system failed|in the virtual test)\b", re.IGNORECASE),
    ]

    def __init__(self, config: Optional[SelfCriticConfig] = None) -> None:
        """Initialize the Self-Critic with configuration."""
        self.config = config or SelfCriticConfig()

    def critique(
        self,
        candidate_text: str,
        initial_confidence: float = 0.8,
        evidence_refs: Optional[Sequence[Union[ThoughtEvidenceRef, Dict[str, Any]]]] = None,
        context: Optional[str] = None,
        is_simulation: bool = False,
        simulation_context: Optional[str] = None,
        candidate_id: Optional[str] = None,
    ) -> CritiqueReport:
        """Audit a candidate thought or conclusion text.
        
        Args:
            candidate_text: The proposition, hypothesis, or conclusion to evaluate.
            initial_confidence: Initial assigned confidence [0.0, 1.0].
            evidence_refs: Supporting evidence references.
            context: Background context or seed question.
            is_simulation: Whether the execution is explicitly in a simulation sandbox.
            simulation_context: Specific simulation scope or scenario description.
            candidate_id: Optional identifier of the candidate.
            
        Returns:
            CritiqueReport containing all findings, issue items, and adjusted confidence.
        """
        if not candidate_text or not candidate_text.strip():
            # Immediate rejection for empty input
            return CritiqueReport(
                candidate_id=candidate_id,
                verdict=CritiqueVerdict.REJECT,
                initial_confidence=initial_confidence,
                adjusted_confidence=0.0,
                issues=[
                    CritiqueIssue(
                        category=CritiqueCategory.UNGROUNDED_PREMISE,
                        severity=CritiqueSeverity.CRITICAL,
                        description="Candidate text is empty or blank.",
                        penalty_weight=1.0,
                    )
                ],
                evidence_assessment=EvidenceAssessment(),
                critique_summary="Candidate rejected: empty input.",
            )

        norm_evidence: List[ThoughtEvidenceRef] = []
        if evidence_refs:
            for item in evidence_refs:
                if isinstance(item, ThoughtEvidenceRef):
                    norm_evidence.append(item)
                elif isinstance(item, dict):
                    norm_evidence.append(ThoughtEvidenceRef(**item))

        issues: List[CritiqueIssue] = []

        # 1. Detect unsupported assumptions
        assumption_issues = self.detect_unsupported_assumptions(candidate_text, norm_evidence)
        issues.extend(assumption_issues)

        # 2. Evaluate evidence strength
        evidence_assessment, evidence_issues = self.evaluate_evidence_strength(
            candidate_text, norm_evidence
        )
        issues.extend(evidence_issues)

        # 3. Detect circular reasoning
        circularity_detected, circularity_issues = self.detect_circularity(candidate_text)
        issues.extend(circularity_issues)

        # 4. Detect contradictions
        contradiction_issues = self.detect_contradictions(candidate_text, context, norm_evidence)
        issues.extend(contradiction_issues)

        # 5. Evaluate simulation boundaries & leakage
        sim_leakage_detected, sim_issues = self.evaluate_simulation_boundaries(
            candidate_text=candidate_text,
            is_simulation=is_simulation,
            simulation_context=simulation_context,
        )
        issues.extend(sim_issues)

        # 6. Counterargument evaluation
        counterarguments = self.identify_counterarguments(candidate_text, context)
        unaddressed_counterargs = [ca for ca in counterarguments if not ca.addressed and ca.plausibility_score >= 0.6]
        if unaddressed_counterargs:
            issues.append(
                CritiqueIssue(
                    category=CritiqueCategory.COUNTERARGUMENT_DEFICIT,
                    severity=CritiqueSeverity.MEDIUM,
                    description=f"Identified {len(unaddressed_counterargs)} plausible counterargument(s) not addressed by candidate.",
                    remediation_suggestion="Address key counter-claims or specify boundary conditions under which proposition holds.",
                    penalty_weight=0.10 * len(unaddressed_counterargs),
                )
            )

        # 7. Confidence adjustment and verdict determination
        total_penalty = sum(issue.penalty_weight for issue in issues)
        adjusted_confidence = max(0.0, min(1.0, initial_confidence - total_penalty))

        # Check for critical fatal flags
        if circularity_detected and adjusted_confidence < self.config.confidence_revision_threshold:
            # Circularity heavily penalizes and cannot be accepted as-is
            pass

        if adjusted_confidence < self.config.confidence_rejection_threshold or any(
            i.severity == CritiqueSeverity.CRITICAL for i in issues
        ):
            verdict = CritiqueVerdict.REJECT
        elif adjusted_confidence < self.config.confidence_revision_threshold or len(issues) > 0:
            verdict = CritiqueVerdict.NEEDS_REVISION
        else:
            verdict = CritiqueVerdict.ACCEPT

        # Build critique summary
        unsupported_count = len(assumption_issues)
        summary_parts = []
        if verdict == CritiqueVerdict.ACCEPT:
            summary_parts.append("Candidate accepted: Well-grounded with coherent logic and sufficient evidence.")
        elif verdict == CritiqueVerdict.NEEDS_REVISION:
            summary_parts.append(f"Candidate requires revision ({len(issues)} issue(s) detected).")
        else:
            summary_parts.append(f"Candidate rejected ({len(issues)} issue(s) detected, confidence dropped to {adjusted_confidence:.2f}).")

        if circularity_detected:
            summary_parts.append("Circular reasoning detected.")
        if sim_leakage_detected:
            summary_parts.append("Simulation leakage detected (unflagged simulation claims).")
        if unsupported_count > 0:
            summary_parts.append(f"{unsupported_count} unsupported assumption(s) identified.")

        critique_summary = " ".join(summary_parts)

        return CritiqueReport(
            candidate_id=candidate_id,
            verdict=verdict,
            initial_confidence=initial_confidence,
            adjusted_confidence=round(adjusted_confidence, 4),
            issues=issues,
            evidence_assessment=evidence_assessment,
            counterarguments=counterarguments,
            circularity_detected=circularity_detected,
            simulation_leakage_detected=sim_leakage_detected,
            unsupported_assumptions_count=unsupported_count,
            critique_summary=critique_summary,
            sanitized_notes=f"Audited {len(norm_evidence)} evidence ref(s). Resulting verdict: {verdict.value}.",
        )

    def detect_unsupported_assumptions(
        self, candidate_text: str, evidence_refs: Sequence[ThoughtEvidenceRef]
    ) -> List[CritiqueIssue]:
        """Detect unwarranted universal claims and premises lacking grounding."""
        issues: List[CritiqueIssue] = []
        has_verified_evidence = any(ref.verified for ref in evidence_refs)

        for pattern in self.UNSUPPORTED_ASSUMPTION_PATTERNS:
            matches = pattern.finditer(candidate_text)
            for match in matches:
                span_text = match.group(0)
                issues.append(
                    CritiqueIssue(
                        category=CritiqueCategory.UNSUPPORTED_ASSUMPTION,
                        severity=CritiqueSeverity.HIGH if not has_verified_evidence else CritiqueSeverity.MEDIUM,
                        description=f"Unsupported sweeping assumption or speculative assertion: '{span_text}'.",
                        text_excerpt=span_text,
                        remediation_suggestion="Qualify the claim with empirical evidence or scope it conditionally.",
                        penalty_weight=self.config.assumption_penalty,
                    )
                )

        # Check for dogmatic assertion without any evidence
        if not evidence_refs and len(candidate_text.split()) > 20:
            if any(word in candidate_text.lower() for word in ["must", "always", "never", "obviously", "guaranteed"]):
                issues.append(
                    CritiqueIssue(
                        category=CritiqueCategory.UNGROUNDED_PREMISE,
                        severity=CritiqueSeverity.MEDIUM,
                        description="Strong categorical assertions made without any supporting evidence references.",
                        remediation_suggestion="Attach authoritative evidence references to corroborate strong assertions.",
                        penalty_weight=self.config.assumption_penalty,
                    )
                )

        return issues

    def evaluate_evidence_strength(
        self, candidate_text: str, evidence_refs: Sequence[ThoughtEvidenceRef]
    ) -> tuple[EvidenceAssessment, List[CritiqueIssue]]:
        """Evaluate evidence quality, corroboration, and verification status."""
        issues: List[CritiqueIssue] = []
        total_refs = len(evidence_refs)

        if total_refs == 0:
            assessment = EvidenceAssessment(
                total_refs=0,
                verified_refs=0,
                strength_score=0.0,
                grounding_notes="No evidence references provided.",
            )
            issues.append(
                CritiqueIssue(
                    category=CritiqueCategory.WEAK_EVIDENCE,
                    severity=CritiqueSeverity.HIGH,
                    description="Candidate lacks any corroborating evidence references.",
                    remediation_suggestion="Retrieve and attach verified evidence from memory or tools.",
                    penalty_weight=self.config.weak_evidence_penalty,
                )
            )
            return assessment, issues

        verified_refs = sum(1 for ref in evidence_refs if ref.verified)
        avg_relevance = sum(ref.relevance_score for ref in evidence_refs) / total_refs
        verification_ratio = verified_refs / total_refs

        # Calculate composite strength score
        strength_score = round(0.6 * verification_ratio + 0.4 * avg_relevance, 4)

        missing_citations: List[str] = []
        # Check if unverified references exist
        unverified_count = total_refs - verified_refs
        if unverified_count > 0:
            for ref in evidence_refs:
                if not ref.verified:
                    missing_citations.append(f"Unverified evidence source '{ref.source}': {ref.content[:60]}")
            
            issues.append(
                CritiqueIssue(
                    category=CritiqueCategory.WEAK_EVIDENCE,
                    severity=CritiqueSeverity.MEDIUM if verified_refs > 0 else CritiqueSeverity.HIGH,
                    description=f"{unverified_count} of {total_refs} evidence references are unverified.",
                    remediation_suggestion="Verify sources against authoritative memory store before asserting high confidence.",
                    penalty_weight=self.config.weak_evidence_penalty * (unverified_count / total_refs),
                )
            )

        assessment = EvidenceAssessment(
            total_refs=total_refs,
            verified_refs=verified_refs,
            strength_score=strength_score,
            missing_citations=missing_citations,
            fabricated_risk=False,
            grounding_notes=f"Coverage: {verified_refs}/{total_refs} verified, avg relevance: {avg_relevance:.2f}.",
        )

        return assessment, issues

    def detect_circularity(self, candidate_text: str) -> tuple[bool, List[CritiqueIssue]]:
        """Detect circular reasoning where premise presupposes conclusion."""
        issues: List[CritiqueIssue] = []
        circularity_found = False

        for pattern in self.CIRCULARITY_PATTERNS:
            if pattern.search(candidate_text):
                circularity_found = True
                match = pattern.search(candidate_text)
                span = match.group(0) if match else candidate_text
                issues.append(
                    CritiqueIssue(
                        category=CritiqueCategory.CIRCULARITY,
                        severity=CritiqueSeverity.CRITICAL,
                        description="Circular reasoning detected: conclusion is presupposed or restates the premise as evidence.",
                        text_excerpt=span[:120],
                        remediation_suggestion="Break the circular dependency by introducing external empirical evidence or independent reasoning steps.",
                        penalty_weight=self.config.circularity_penalty,
                    )
                )
                break

        # Additional structural circularity heuristics (e.g. "X because of X")
        stop_words = {"that", "this", "with", "from", "have", "were", "been", "which", "their", "there", "what", "when", "where", "also", "into", "more", "does", "than", "them", "some", "such", "then", "will", "would", "could", "should"}
        sentences = [s.strip() for s in re.split(r"[.!?]", candidate_text) if len(s.strip()) > 5]
        for s in sentences:
            if " because " in s.lower():
                parts = s.lower().split(" because ")
                if len(parts) == 2:
                    p1_words = {w for w in re.findall(r"\b[a-z]{4,}\b", parts[0]) if w not in stop_words}
                    p2_words = {w for w in re.findall(r"\b[a-z]{4,}\b", parts[1]) if w not in stop_words}
                    if p1_words and p2_words and len(p1_words.intersection(p2_words)) >= len(p1_words) * 0.8 and len(p1_words) <= 4:
                        if not circularity_found:
                            circularity_found = True
                            issues.append(
                                CritiqueIssue(
                                    category=CritiqueCategory.CIRCULARITY,
                                    severity=CritiqueSeverity.CRITICAL,
                                    description=f"Tautological explanation: '{s}' restates the premise as the cause.",
                                    text_excerpt=s,
                                    remediation_suggestion="Provide non-tautological evidence.",
                                    penalty_weight=self.config.circularity_penalty,
                                )
                            )
                            break

        return circularity_found, issues

    def detect_contradictions(
        self,
        candidate_text: str,
        context: Optional[str],
        evidence_refs: Sequence[ThoughtEvidenceRef],
    ) -> List[CritiqueIssue]:
        """Detect direct contradictions within candidate text or against verified context."""
        issues: List[CritiqueIssue] = []
        lower_cand = candidate_text.lower()

        # Direct intra-text contradiction pairs
        contradiction_pairs = [
            (r"\b(is safe|completely safe|zero risk)\b", r"\b(causes crash|high risk|will fail|lethal error|data loss)\b"),
            (r"\b(always enabled|permanently on)\b", r"\b(disabled|turned off|inactive)\b"),
            (r"\b(8\s*gb|memory is 8gb|limit is 8gb)\b", r"\b(allocate 16\s*gb|allocate 32\s*gb|allocating 16gb is safe)\b"),
            (r"\b(success|succeeded|completed successfully)\b", r"\b(failed completely|terminated with error|unsuccessful)\b"),
        ]

        for pos_pat, neg_pat in contradiction_pairs:
            if re.search(pos_pat, lower_cand) and re.search(neg_pat, lower_cand):
                issues.append(
                    CritiqueIssue(
                        category=CritiqueCategory.CONTRADICTION,
                        severity=CritiqueSeverity.CRITICAL,
                        description="Internal logical contradiction detected between mutually exclusive assertions.",
                        text_excerpt=candidate_text[:140],
                        remediation_suggestion="Resolve conflicting claims and align conclusion with empirical constraints.",
                        penalty_weight=self.config.contradiction_penalty,
                    )
                )

        # Context vs Candidate contradiction
        if context:
            lower_ctx = context.lower()
            if "read-only" in lower_ctx and any(w in lower_cand for w in ["write to", "modify database", "overwrite file"]):
                issues.append(
                    CritiqueIssue(
                        category=CritiqueCategory.CONTRADICTION,
                        severity=CritiqueSeverity.HIGH,
                        description="Candidate proposes write/mutation operations in an explicitly read-only context.",
                        remediation_suggestion="Restrict operations to read-only semantics to adhere to contextual constraints.",
                        penalty_weight=self.config.contradiction_penalty,
                    )
                )

        return issues

    def evaluate_simulation_boundaries(
        self,
        candidate_text: str,
        is_simulation: bool,
        simulation_context: Optional[str],
    ) -> tuple[bool, List[CritiqueIssue]]:
        """Verify simulation boundaries and detect unflagged simulation leakage."""
        issues: List[CritiqueIssue] = []
        leakage_detected = False

        contains_sim_markers = any(pattern.search(candidate_text) for pattern in self.SIMULATION_MARKERS)

        if contains_sim_markers and not is_simulation and not simulation_context:
            leakage_detected = True
            issues.append(
                CritiqueIssue(
                    category=CritiqueCategory.SIMULATION_LEAKAGE,
                    severity=CritiqueSeverity.CRITICAL,
                    description="Simulation assertions or hypothetical sandbox events detected in durable/factual conclusion without simulation tagging.",
                    text_excerpt=candidate_text[:120],
                    remediation_suggestion="Tag candidate with explicit simulation context (is_simulation=True) or remove hypothetical claims from factual record.",
                    penalty_weight=self.config.simulation_leakage_penalty,
                )
            )

        return leakage_detected, issues

    def identify_counterarguments(
        self, candidate_text: str, context: Optional[str]
    ) -> List[CounterargumentItem]:
        """Identify potential counter-claims and evaluate if candidate addresses them."""
        counterargs: List[CounterargumentItem] = []
        lower_cand = candidate_text.lower()

        # Domain-agnostic counterargument heuristics
        if "disable" in lower_cand or "remove" in lower_cand:
            addressed = "backward compatibility" in lower_cand or "legacy" in lower_cand or "fallback" in lower_cand
            counterargs.append(
                CounterargumentItem(
                    claim="Disabling or removing components",
                    counter_claim="May break backward compatibility or downstream legacy dependents.",
                    plausibility_score=0.75,
                    addressed=addressed,
                )
            )

        if "cache" in lower_cand and "infinite" in lower_cand or "forever" in lower_cand:
            addressed = "invalidation" in lower_cand or "ttl" in lower_cand or "eviction" in lower_cand
            counterargs.append(
                CounterargumentItem(
                    claim="Long-term or infinite caching",
                    counter_claim="Risk of stale data and unbounded memory growth without explicit TTL/invalidation.",
                    plausibility_score=0.85,
                    addressed=addressed,
                )
            )

        if "concurrency" in lower_cand or "parallel" in lower_cand:
            addressed = "lock" in lower_cand or "race" in lower_cand or "thread-safe" in lower_cand or "mutex" in lower_cand
            counterargs.append(
                CounterargumentItem(
                    claim="Increasing concurrency or parallelism",
                    counter_claim="Risk of race conditions and resource contention under high load.",
                    plausibility_score=0.70,
                    addressed=addressed,
                )
            )

        return counterargs
