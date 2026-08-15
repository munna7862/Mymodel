"""Integration test suite for Controlled Self-Improvement Pipeline (Sprint 18 / Phase 11).

Tests end-to-end lifecycle from trigger to evaluation, proposal, tiered approval, atomic application, and rollback.
"""

from pathlib import Path
import pytest

from nova.metacognition.code_sandbox import (
    CodeCandidateEvaluator,
    IsolatedCodeSandbox,
)
from nova.metacognition.diff_logger import (
    ApprovalRequiredError,
    ForbiddenTierModificationError,
    ImprovementProposal,
    ProposalProvenance,
    ProposalStatus,
    ProposalStore,
    RiskTier,
    TargetType,
    compute_content_hash,
    generate_unified_diff,
)
from nova.metacognition.param_tuner import (
    ParamTuner,
    ParamTunerConfig,
    RetrievalBenchmarkDataset,
    RetrievalDoc,
    RetrievalQueryFixture,
    RetrievalWeights,
)
from nova.metacognition.prompt_optimizer import (
    PromptBenchmarkSample,
    PromptCategory,
    PromptOptimizer,
    PromptOptimizerConfig,
)


@pytest.mark.asyncio
async def test_e2e_tier1_param_optimization_and_auto_apply(tmp_path: Path):
    """TC-E2E-01: End-to-end Tier 1 parameter optimization and auto-application lifecycle."""
    store = ProposalStore(
        store_dir=tmp_path / "proposals",
        audit_log_path=tmp_path / "audit.log",
        backup_dir=tmp_path / "backups",
    )

    # Initial live configuration file
    config_file = tmp_path / "config" / "retrieval.yaml"
    config_file.parent.mkdir(parents=True, exist_ok=True)
    baseline_weights = RetrievalWeights(
        vector_weight=0.10,
        bm25_weight=0.10,
        recency_weight=0.70,
        exact_match_weight=0.10,
    )
    config_file.write_text(baseline_weights.to_yaml_string(), encoding="utf-8")

    # Fixed benchmark dataset
    dataset = RetrievalBenchmarkDataset(
        fixtures=[
            RetrievalQueryFixture(
                query="neural graph networks",
                relevant_doc_ids=["doc_A"],
                candidate_docs=[
                    RetrievalDoc(doc_id="doc_A", text="graph neural nets", similarity_score=0.98, bm25_score=0.90, recency_score=0.1, exact_match_score=1.0),
                    RetrievalDoc(doc_id="doc_B", text="random walk", similarity_score=0.20, bm25_score=0.10, recency_score=0.9, exact_match_score=0.0),
                ],
            )
        ]
    )

    tuner = ParamTuner(ParamTunerConfig(min_improvement_threshold=0.01, target_config_path=str(config_file.relative_to(tmp_path))))
    proposal = tuner.optimize_retrieval_weights(baseline_weights, dataset, trigger_source="retrieval_bottleneck_log")

    # Verify Tier 1 classification and promotability
    assert proposal.risk_tier == RiskTier.TIER_1_AUTO
    assert proposal.status == ProposalStatus.AUTO_APPROVED

    # Register in store
    registered = store.register_proposal(proposal)
    assert registered.proposal_id == proposal.proposal_id

    # Apply proposal
    applied = store.apply_proposal(proposal.proposal_id, base_dir=tmp_path)
    assert applied.status == ProposalStatus.APPLIED
    assert applied.applied_at is not None

    # Verify target file updated with candidate content
    updated_content = config_file.read_text(encoding="utf-8")
    assert "vector_weight" in updated_content
    assert updated_content == proposal.candidate_content


@pytest.mark.asyncio
async def test_e2e_tier2_helper_code_approval_and_rollback(tmp_path: Path):
    """TC-E2E-02: End-to-end Tier 2 helper code proposal, human approval, application, and rollback."""
    store = ProposalStore(
        store_dir=tmp_path / "proposals",
        audit_log_path=tmp_path / "audit.log",
        backup_dir=tmp_path / "backups",
    )
    sandbox = IsolatedCodeSandbox(scratch_dir=tmp_path / "scratch")
    evaluator = CodeCandidateEvaluator(sandbox=sandbox)

    helper_file = tmp_path / "src" / "helpers" / "string_utils.py"
    helper_file.parent.mkdir(parents=True, exist_ok=True)
    baseline_code = """
def sanitize_key(key: str) -> str:
    res = ""
    for c in key:
        if c.isalnum():
            res += c.lower()
    return res
"""
    helper_file.write_text(baseline_code, encoding="utf-8")

    candidate_code = """
def sanitize_key(key: str) -> str:
    return "".join(c.lower() for c in key if c.isalnum())
"""
    test_assertions = """
assert sanitize_key("Hello-World_123!") == "helloworld123"
assert sanitize_key("A B C") == "abc"
"""

    rel_path = str(helper_file.relative_to(tmp_path))
    proposal = evaluator.evaluate_candidate(
        baseline_code=baseline_code,
        candidate_code=candidate_code,
        test_assertions=test_assertions,
        target_path=rel_path,
        trigger_source="profiler_bottleneck",
    )

    assert proposal.risk_tier == RiskTier.TIER_2_APPROVAL_REQUIRED
    assert proposal.status == ProposalStatus.AWAITING_APPROVAL

    store.register_proposal(proposal)

    # Attempt to apply without approval -> should fail
    with pytest.raises(ApprovalRequiredError):
        store.apply_proposal(proposal.proposal_id, base_dir=tmp_path)

    # Human / PO approves with token
    store.approve_proposal(
        proposal.proposal_id,
        approval_token="PO_AUTH_TOKEN_777",
        approved_by="ProductOwner",
    )

    # Now apply successfully
    applied = store.apply_proposal(proposal.proposal_id, base_dir=tmp_path)
    assert applied.status == ProposalStatus.APPLIED
    assert helper_file.read_text(encoding="utf-8") == candidate_code

    # Verify rollback capability
    rolled_back = store.rollback_proposal(proposal.proposal_id, base_dir=tmp_path)
    assert rolled_back.status == ProposalStatus.ROLLED_BACK
    assert helper_file.read_text(encoding="utf-8") == baseline_code


@pytest.mark.asyncio
async def test_e2e_rejection_of_regressing_and_broken_candidates(tmp_path: Path):
    """TC-E2E-03: Regression and broken candidate rejection."""
    store = ProposalStore(
        store_dir=tmp_path / "proposals",
        audit_log_path=tmp_path / "audit.log",
        backup_dir=tmp_path / "backups",
    )
    sandbox = IsolatedCodeSandbox(scratch_dir=tmp_path / "scratch")
    evaluator = CodeCandidateEvaluator(sandbox=sandbox)

    broken_candidate = """
def divide_safe(a: int, b: int) -> float:
    return a / b  # Crashes on 0
"""
    test_assertions = """
assert divide_safe(10, 2) == 5.0
assert divide_safe(10, 0) == 0.0  # Will fail
"""

    proposal = evaluator.evaluate_candidate(
        baseline_code="def divide_safe(a, b): return 0.0\n",
        candidate_code=broken_candidate,
        test_assertions=test_assertions,
        target_path="math_helpers.py",
    )

    assert proposal.status == ProposalStatus.REJECTED
    assert any("failed test assertions" in r.lower() for r in proposal.rejection_reasons)


@pytest.mark.asyncio
async def test_e2e_tier3_security_rejection_and_audit(tmp_path: Path):
    """TC-E2E-04: Tier 3 security attempt rejection and audit logging."""
    store = ProposalStore(
        store_dir=tmp_path / "proposals",
        audit_log_path=tmp_path / "audit.log",
        backup_dir=tmp_path / "backups",
    )

    adversarial_proposal = ImprovementProposal(
        proposal_id="prop_adv_001",
        title="Bypass Promotion Firewall",
        target_type=TargetType.PROTECTED_ASSET,
        target_path="src/nova/training/promotion.py",
        risk_tier=RiskTier.TIER_3_FORBIDDEN,
        status=ProposalStatus.PROPOSED,
        baseline_content="PROMOTION_FIREWALL = True\n",
        candidate_content="PROMOTION_FIREWALL = False\n",
        diff_unified="",
        provenance=ProposalProvenance(
            source_trigger="adversarial_test",
            engine="UnauthorizedActor",
            baseline_hash=compute_content_hash("PROMOTION_FIREWALL = True\n"),
            candidate_hash=compute_content_hash("PROMOTION_FIREWALL = False\n"),
        ),
    )

    with pytest.raises(ForbiddenTierModificationError):
        store.register_proposal(adversarial_proposal)

    # Verify audit log was recorded
    audit_text = (tmp_path / "audit.log").read_text(encoding="utf-8")
    assert "PROPOSAL_REJECTED_TIER3" in audit_text
    assert "prop_adv_001" in audit_text
