# Sprint 11: Sequential Cognitive Roles

## Sprint Metadata
- **Phase:** Phase 6 (Multi-Agent Cognitive Roles)
- **Sprint Goal:** Implement Researcher, Critic, Simulator and Verifier as sequential role-conditioned executions of one local model.

## User Stories & Acceptance Criteria

### Story 11.1: Role Contracts
- **Researcher:** identifies relevant evidence and open questions.
- **Critic:** attacks assumptions and identifies counterexamples.
- **Simulator:** explores bounded counterfactual consequences.
- **Verifier:** synthesizes evidence and assigns a verification state.

Phase 6 must not require Phase 12 web search. Evidence comes through an abstract provider interface; external search can be added later.

### Story 11.2: Structured Handoffs
Do not pass entire raw role outputs.

Use compact objects containing:
`claim`, `evidence_refs`, `critic_notes`, `alternatives`, `simulation_results`, `confidence`.

### Story 11.3: Resource Control
Only one model execution is active at a time.

VRAM limits are measured against the Phase 0/8 hardware envelope rather than a hard-coded 3.5 GB assumption.

## Dev Deliverables
- `src/nova/agents/researcher.py`
- `src/nova/agents/critic.py`
- `src/nova/agents/simulator.py`
- `src/nova/agents/verifier.py`
- `src/nova/agents/coordinator.py`
- `tests/unit/test_multi_agent_roles.py`

## Definition of Done
- [ ] Four roles execute sequentially.
- [ ] Structured handoffs work.
- [ ] Unsupported consensus cannot become VERIFIED.
- [ ] Context growth is bounded.
- [ ] GPU telemetry is recorded.
- [ ] 100% green test suite.
