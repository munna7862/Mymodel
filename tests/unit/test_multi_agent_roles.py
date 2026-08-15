"""Comprehensive unit and integration test suite for Sequential Multi-Agent Cognitive Roles (Sprint 11)."""

import asyncio
import json
import pytest
from pydantic import ValidationError

from nova.agents.coordinator import SequentialCognitiveCoordinator
from nova.agents.critic import CriticRole
from nova.agents.researcher import EvidenceProvider, InMemoryEvidenceProvider, ResearcherRole
from nova.agents.schemas import (
    CognitiveHandoff,
    EvidenceItem,
    RoleConfig,
    RoleExecutionTelemetry,
    RoleType,
    SequentialPipelineConfig,
    SimulationBranch,
    SimulationOutput,
    SimulationStep,
)
from nova.agents.simulator import SimulatorRole
from nova.agents.verifier import VerifierRole
from nova.learning.schemas import VerificationState
from nova.model.mock import MockProvider
from nova.model.schemas import GenerationRequest


@pytest.fixture
def mock_evidence_provider() -> InMemoryEvidenceProvider:
    provider = InMemoryEvidenceProvider()
    provider.add_evidence(
        EvidenceItem(
            content="Empirical thermodynamic evidence confirms water boiling point at 1 atm is 100°C.",
            source="lab_experiments",
            confidence=0.98,
            relevance_score=1.0,
        )
    )
    provider.add_evidence(
        EvidenceItem(
            content="Elevation and atmospheric pressure changes alter liquid boiling points dynamically.",
            source="physics_handbook",
            confidence=0.95,
            relevance_score=0.9,
        )
    )
    return provider


@pytest.fixture
def mock_model_provider() -> MockProvider:
    research_json = json.dumps({
        "sub_questions": ["What is the boiling point at standard pressure?", "How does elevation affect boiling?"],
        "unresolved_questions": [],
        "confidence": 0.92,
        "summary": "Solid thermodynamic data confirming 100°C boiling point at 1 atm."
    })
    
    critic_json = json.dumps({
        "assumptions_challenged": [
            {
                "assumption": "Assumes standard 1 atm pressure",
                "counterexample": "At high altitude (e.g. Mount Everest), water boils at ~68°C",
                "severity": 0.25,
                "reasoning": "Standard temperature applies only at 1 atmosphere."
            }
        ],
        "counterexamples": ["High altitude boiling at 68°C"],
        "vulnerability_score": 0.2,
        "critic_notes": ["Valid at 1 atm, diverges under variable pressure."],
        "alternative_hypotheses": ["Boiling point is a function of ambient atmospheric pressure."],
        "is_robust": True
    })

    sim_json = json.dumps({
        "counterfactual_premise": "What if pressure is reduced to 0.5 atm?",
        "branches": [
            {
                "counterfactual_premise": "Reduced pressure environment (0.5 atm)",
                "steps": [
                    {
                        "step_index": 1,
                        "action_or_event": "Decrease pressure chamber to 0.5 atm",
                        "state_delta": "Pressure halved",
                        "observed_consequence": "Water boils at 81°C"
                    }
                ],
                "outcome": "Boiling temperature dropped predictably with pressure reduction.",
                "divergence_score": 0.3,
                "plausibility": 0.9
            }
        ],
        "key_vulnerabilities_exposed": ["Pressure dependency"],
        "overall_divergence": 0.3,
        "summary": "Simulation verified thermodynamic pressure relationship."
    })

    verifier_json = json.dumps({
        "verification_state": "VERIFIED",
        "corroboration_score": 0.95,
        "confidence": 0.94,
        "critic_rebuttals": ["Standard 1 atm qualification explicitly bounds the claim."],
        "simulation_findings": ["Simulation demonstrated predictable thermodynamic relationship."],
        "synthesis_summary": "Claim is rigorously verified under standard pressure conditions.",
        "unresolved_issues": []
    })

    mapping = {
        "You are the RESEARCHER": research_json,
        "You are the CRITIC": critic_json,
        "You are the SIMULATOR": sim_json,
        "You are the VERIFIER": verifier_json,
    }

    return MockProvider(
        model_name="mock-dolphin-agent",
        response_mapping=mapping,
        default_response=verifier_json,
    )


# ==============================================================================
# Category A: Individual Role Contracts & Schema Validation
# ==============================================================================

@pytest.mark.asyncio
async def test_tc_role_01_researcher_happy_path(mock_model_provider, mock_evidence_provider):
    """TC-ROLE-01: Researcher role identifies evidence, decomposes questions, and updates handoff."""
    researcher = ResearcherRole(mock_model_provider, mock_evidence_provider)
    handoff = CognitiveHandoff(claim="Water boils at 100°C under 1 atm pressure.")

    result_handoff = await researcher.execute(handoff)

    assert result_handoff.research is not None
    assert len(result_handoff.research.evidence_items) >= 1
    assert len(result_handoff.research.sub_questions) >= 1
    assert result_handoff.confidence >= 0.8
    assert result_handoff.current_stage == RoleType.CRITIC
    assert "researcher" in result_handoff.stage_history


@pytest.mark.asyncio
async def test_tc_role_02_researcher_evidence_fallback(mock_model_provider):
    """TC-ROLE-02: Researcher handles empty evidence provider gracefully with lower confidence."""
    empty_provider = InMemoryEvidenceProvider()
    researcher = ResearcherRole(mock_model_provider, empty_provider)
    handoff = CognitiveHandoff(claim="Unknown unrecorded phenomenon in deep space.")

    result_handoff = await researcher.execute(handoff)

    assert result_handoff.research is not None
    assert len(result_handoff.research.evidence_items) == 0
    assert result_handoff.current_stage == RoleType.CRITIC


@pytest.mark.asyncio
async def test_tc_role_03_critic_assumption_attack(mock_model_provider):
    """TC-ROLE-03: Critic attacks assumptions, discovers counterexamples, and scores vulnerability."""
    critic = CriticRole(mock_model_provider)
    handoff = CognitiveHandoff(
        claim="Water boils at 100°C under 1 atm pressure.",
        evidence_refs=["lab_experiments: Water boils at 100°C at 1 atm"],
    )

    result_handoff = await critic.execute(handoff)

    assert result_handoff.critic is not None
    assert len(result_handoff.critic.assumptions_challenged) >= 1
    assert len(result_handoff.critic.counterexamples) >= 1
    assert 0.0 <= result_handoff.critic.vulnerability_score <= 1.0
    assert result_handoff.current_stage == RoleType.SIMULATOR
    assert "critic" in result_handoff.stage_history


@pytest.mark.asyncio
async def test_tc_role_04_critic_robust_claim_evaluation():
    """TC-ROLE-04: Critic evaluates robust claim with heuristic fallback."""
    provider = MockProvider(default_response="MALFORMED_NON_JSON")
    critic = CriticRole(provider)
    handoff = CognitiveHandoff(
        claim="2 + 2 = 4 in standard arithmetic",
        evidence_refs=["math: arithmetic identity"],
    )

    result_handoff = await critic.execute(handoff)
    assert result_handoff.critic is not None
    assert result_handoff.critic.is_robust is True
    assert result_handoff.critic.vulnerability_score <= 0.3


@pytest.mark.asyncio
async def test_tc_role_05_simulator_bounded_branching(mock_model_provider):
    """TC-ROLE-05: Simulator explores bounded counterfactual branches."""
    simulator = SimulatorRole(mock_model_provider, max_branches=2, max_steps_per_branch=3)
    handoff = CognitiveHandoff(
        claim="Water boils at 100°C under 1 atm pressure.",
        alternatives=["Atmospheric pressure reduction"],
    )

    result_handoff = await simulator.execute(handoff)

    assert result_handoff.simulation is not None
    assert len(result_handoff.simulation.branches) >= 1
    assert len(result_handoff.simulation.branches[0].steps) <= 3
    assert result_handoff.current_stage == RoleType.VERIFIER
    assert "simulator" in result_handoff.stage_history


@pytest.mark.asyncio
async def test_tc_role_06_simulator_non_explosive_bound_gate():
    """TC-ROLE-06: Simulator enforces maximum branch and step ceilings against runaway LLM responses."""
    many_branches = {
        "counterfactual_premise": "Unbounded explosion scenario",
        "branches": [
            {
                "counterfactual_premise": f"Branch {i}",
                "steps": [{"step_index": j, "action_or_event": f"E{j}", "state_delta": f"D{j}", "observed_consequence": f"C{j}"} for j in range(10)],
                "outcome": f"Outcome {i}",
                "divergence_score": 0.5,
                "plausibility": 0.5,
            }
            for i in range(10)
        ],
        "key_vulnerabilities_exposed": [],
        "overall_divergence": 0.5,
        "summary": "Deep explosion",
    }
    provider = MockProvider(default_response=json.dumps(many_branches))
    simulator = SimulatorRole(provider, max_branches=2, max_steps_per_branch=3)
    handoff = CognitiveHandoff(claim="Runaway branching test.")

    result_handoff = await simulator.execute(handoff)

    assert len(result_handoff.simulation.branches) <= 2
    for b in result_handoff.simulation.branches:
        assert len(b.steps) <= 3


@pytest.mark.asyncio
async def test_tc_role_07_verifier_strong_corroboration(mock_model_provider):
    """TC-ROLE-07: Verifier synthesizes multi-perspective evidence and assigns VERIFIED state."""
    verifier = VerifierRole(mock_model_provider)
    handoff = CognitiveHandoff(
        claim="Water boils at 100°C under 1 atm pressure.",
        evidence_refs=["lab_experiments: Water boils at 100°C at 1 atm"],
        critic_notes=["Pressure is bounded to 1 atm."],
        simulation_results=["Pressure test confirms thermodynamic curve."],
    )

    result_handoff = await verifier.execute(handoff)

    assert result_handoff.verification is not None
    assert result_handoff.verification.verification_state == VerificationState.VERIFIED
    assert result_handoff.verification.confidence >= 0.8
    assert "verifier" in result_handoff.stage_history


@pytest.mark.asyncio
async def test_tc_role_08_verifier_refutation_on_counterexamples():
    """TC-ROLE-08: Verifier assigns CONTRADICTED when severe unrefuted counterexamples exist."""
    provider = MockProvider(default_response="MALFORMED_PROMPT_FALLBACK")
    verifier = VerifierRole(provider)

    from nova.agents.schemas import CriticOutput
    critic_payload = CriticOutput(
        claim="All swans are white.",
        assumptions_challenged=[],
        counterexamples=["Black swans (Cygnus atratus) observed natively in Australia."],
        vulnerability_score=0.9,
        critic_notes=["Empirically contradicted by Australian black swans."],
        alternative_hypotheses=["Swans have multiple pigmentation phenotypes."],
        is_robust=False,
    )

    handoff = CognitiveHandoff(
        claim="All swans are white.",
        critic=critic_payload,
        evidence_refs=[],
    )

    result_handoff = await verifier.execute(handoff)

    assert result_handoff.verification is not None
    assert result_handoff.verification.verification_state == VerificationState.CONTRADICTED
    assert result_handoff.confidence <= 0.3


# ==============================================================================
# Category B: Structured Compact Handoffs & Anti-Bloat Invariants
# ==============================================================================

@pytest.mark.asyncio
async def test_tc_handoff_01_full_pipeline_progression(mock_model_provider, mock_evidence_provider):
    """TC-HANDOFF-01: Full 4-stage sequential handoff progression executes end-to-end."""
    coordinator = SequentialCognitiveCoordinator(mock_model_provider, mock_evidence_provider)

    result = await coordinator.run("Water boils at 100°C under 1 atm pressure.")

    assert result.success is True
    assert result.final_state == VerificationState.VERIFIED
    assert result.handoff.research is not None
    assert result.handoff.critic is not None
    assert result.handoff.simulation is not None
    assert result.handoff.verification is not None
    assert result.handoff.stage_history == ["researcher", "critic", "simulator", "verifier"]


def test_tc_handoff_02_context_growth_boundedness():
    """TC-HANDOFF-02: Compact context prompt remains bounded in size across deep executions."""
    handoff = CognitiveHandoff(
        claim="Complex quantum entanglement across macroscopic distances.",
        evidence_refs=[f"ref_{i}: detailed experimental proof {i}" for i in range(50)],
        critic_notes=[f"criticism_{i}: vulnerability notes {i}" for i in range(50)],
        alternatives=[f"alt_{i}: alternative theory {i}" for i in range(50)],
        simulation_results=[f"sim_{i}: consequence branch {i}" for i in range(50)],
        compact_summary="High-level synthesis summary of previous stages.",
    )

    prompt = handoff.compact_context_prompt(RoleType.VERIFIER)

    # Assert bounded length (under 2000 chars) despite 200 raw items
    assert len(prompt) < 2000
    assert "Focal Claim:" in prompt
    assert "Target Role Assignment: VERIFIER" in prompt


def test_tc_handoff_03_schema_type_safety_validation():
    """TC-HANDOFF-03: Pydantic schemas enforce type safety and reject invalid bounds."""
    with pytest.raises(ValidationError):
        # Invalid confidence > 1.0
        CognitiveHandoff(claim="Test", confidence=1.5)

    with pytest.raises(ValidationError):
        # Invalid confidence < 0.0
        CognitiveHandoff(claim="Test", confidence=-0.1)

    with pytest.raises(ValidationError):
        # Empty claim min_length=1
        CognitiveHandoff(claim="")


def test_tc_handoff_04_immutability_of_claim_lineage():
    """TC-HANDOFF-04: Claim ID and focal claim remain stable throughout lifecycle."""
    c_id = "test-claim-uuid-1234"
    handoff = CognitiveHandoff(claim="Photosynthesis converts sunlight into glucose.", claim_id=c_id)

    assert handoff.claim_id == c_id
    assert handoff.claim == "Photosynthesis converts sunlight into glucose."


# ==============================================================================
# Category C: Resource Control, Concurrency & GPU Telemetry
# ==============================================================================

@pytest.mark.asyncio
async def test_tc_res_01_single_model_sequential_lock(mock_model_provider, mock_evidence_provider):
    """TC-RES-01: Single model lock guarantees sequential execution without concurrency."""
    active_inferences = 0
    max_concurrent = 0

    class LockingMockProvider(MockProvider):
        async def generate(self, request: GenerationRequest):
            nonlocal active_inferences, max_concurrent
            active_inferences += 1
            max_concurrent = max(max_concurrent, active_inferences)
            await asyncio.sleep(0.01)
            active_inferences -= 1
            return await super().generate(request)

    locking_provider = LockingMockProvider(response_mapping=mock_model_provider.response_mapping)
    coordinator = SequentialCognitiveCoordinator(locking_provider, mock_evidence_provider)

    result = await coordinator.run("Photosynthesis efficiency limits.")

    assert result.success is True
    assert max_concurrent == 1
    assert result.telemetry.single_model_lock_verified is True


@pytest.mark.asyncio
async def test_tc_res_02_gpu_vram_telemetry_recording(mock_model_provider, mock_evidence_provider):
    """TC-RES-02: Telemetry metrics capture stage timings, tokens, and durations."""
    coordinator = SequentialCognitiveCoordinator(mock_model_provider, mock_evidence_provider)

    result = await coordinator.run("Thermodynamic entropy laws.")

    assert result.telemetry is not None
    assert "researcher" in result.telemetry.stage_timings_ms
    assert "critic" in result.telemetry.stage_timings_ms
    assert "simulator" in result.telemetry.stage_timings_ms
    assert "verifier" in result.telemetry.stage_timings_ms
    assert result.telemetry.total_duration_ms > 0.0


@pytest.mark.asyncio
async def test_tc_res_03_wall_clock_timeout_circuit_breaker(mock_evidence_provider):
    """TC-RES-03: Global timeout circuit breaker terminates gracefully when execution exceeds budget."""
    class StallingProvider(MockProvider):
        async def generate(self, request: GenerationRequest):
            await asyncio.sleep(2.0)
            return await super().generate(request)

    config = SequentialPipelineConfig(timeout_seconds=0.1)
    coordinator = SequentialCognitiveCoordinator(StallingProvider(), mock_evidence_provider, config=config)

    result = await coordinator.run("Slow computational physics.")

    assert result.success is False
    assert result.error is not None
    assert "timed out" in result.error.lower()


@pytest.mark.asyncio
async def test_tc_res_04_stage_observer_callback(mock_model_provider, mock_evidence_provider):
    """TC-RES-04: Observer callback receives stage updates for live streaming."""
    observed_stages = []

    async def observer(stage: RoleType, handoff: CognitiveHandoff):
        observed_stages.append(stage)

    coordinator = SequentialCognitiveCoordinator(
        mock_model_provider,
        mock_evidence_provider,
        stage_observer=observer,
    )

    result = await coordinator.run("Gravitational lensing observation.")

    assert result.success is True
    assert observed_stages == [
        RoleType.RESEARCHER,
        RoleType.CRITIC,
        RoleType.SIMULATOR,
        RoleType.VERIFIER,
    ]


# ==============================================================================
# Category D: Anti-Consensus Firewall & Epistemic Boundaries
# ==============================================================================

@pytest.mark.asyncio
async def test_tc_firewall_01_unsupported_consensus_firewall(mock_evidence_provider):
    """TC-FIREWALL-01: Multi-agent consensus without empirical evidence CANNOT become VERIFIED."""
    # Model returns VERIFIED in raw text, but handoff has ZERO evidence references
    consensus_without_evidence_json = json.dumps({
        "verification_state": "VERIFIED",
        "corroboration_score": 0.9,
        "confidence": 0.95,
        "critic_rebuttals": [],
        "simulation_findings": [],
        "synthesis_summary": "All agents unanimously agree this mythical entity exists.",
        "unresolved_issues": []
    })

    provider = MockProvider(default_response=consensus_without_evidence_json)
    verifier = VerifierRole(provider, strict_anti_consensus=True)

    # Empty evidence_refs
    handoff = CognitiveHandoff(
        claim="Invisible magical leprechauns live in clouds.",
        evidence_refs=[],
    )

    result_handoff = await verifier.execute(handoff)

    # Anti-consensus firewall MUST downgrade VERIFIED to HYPOTHESIS
    assert result_handoff.verification.verification_state != VerificationState.VERIFIED
    assert result_handoff.verification.verification_state == VerificationState.HYPOTHESIS
    assert result_handoff.confidence <= 0.50


@pytest.mark.asyncio
async def test_tc_firewall_02_simulation_non_contamination():
    """TC-FIREWALL-02: Counterfactual simulation branches are isolated from empirical facts."""
    sim_output = SimulationOutput(
        claim="Global sea levels rise by 50 meters tomorrow.",
        counterfactual_premise="Hypothetical instantaneous ice melt scenario",
        branches=[
            SimulationBranch(
                counterfactual_premise="Instant 50m rise",
                steps=[
                    SimulationStep(
                        step_index=1,
                        action_or_event="Ice caps vanish instantly",
                        state_delta="Water volume expands",
                        observed_consequence="Coastal inundation",
                    )
                ],
                outcome="Simulation complete.",
                divergence_score=0.9,
                plausibility=0.1,
            )
        ],
        key_vulnerabilities_exposed=["Instantaneous thermodynamic impossibility"],
        overall_divergence=0.9,
        summary="Synthetic scenario.",
    )

    handoff = CognitiveHandoff(
        claim="Global sea levels rise by 50 meters tomorrow.",
        simulation=sim_output,
        simulation_results=[b.outcome for b in sim_output.branches],
        evidence_refs=[],
    )

    provider = MockProvider(default_response=json.dumps({
        "verification_state": "VERIFIED",
        "corroboration_score": 0.9,
        "confidence": 0.9,
        "synthesis_summary": "Agreed based on simulation",
    }))

    verifier = VerifierRole(provider, strict_anti_consensus=True)
    result_handoff = await verifier.execute(handoff)

    assert result_handoff.verification.verification_state != VerificationState.VERIFIED
    assert result_handoff.verification.verification_state == VerificationState.HYPOTHESIS


@pytest.mark.asyncio
async def test_tc_firewall_03_dialectical_critic_veto(mock_model_provider):
    """TC-FIREWALL-03: Critic critical vulnerability (>= 0.7) vetoes promotion to VERIFIED."""
    from nova.agents.schemas import CriticOutput
    
    # Severe unrefuted critic vulnerability
    critic_output = CriticOutput(
        claim="Perpetual motion machine generates free energy.",
        assumptions_challenged=[],
        counterexamples=["First and second laws of thermodynamics."],
        vulnerability_score=0.95,
        critic_notes=["Violates fundamental conservation of energy."],
        alternative_hypotheses=[],
        is_robust=False,
    )

    handoff = CognitiveHandoff(
        claim="Perpetual motion machine generates free energy.",
        critic=critic_output,
        evidence_refs=["lab_ref: dubious unconfirmed report"],
    )

    verifier = VerifierRole(mock_model_provider, strict_anti_consensus=True)
    result_handoff = await verifier.execute(handoff)

    # Critic veto must force CONTRADICTED
    assert result_handoff.verification.verification_state == VerificationState.CONTRADICTED
    assert result_handoff.confidence <= 0.30
