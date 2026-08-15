# Phase 6 Plan: Multi-Agent Cognitive Roles

## 1. Executive Objective

Create specialized cognitive roles using one local Dolphin 3B model sequentially.

Roles:

```text
Researcher
Critic
Simulator
Verifier
```

These are role-conditioned executions, not four persistent model instances.

## 2. Architecture

```text
NOVA
  ↓
Researcher
  ↓
Critic
  ↓
Simulator
  ↓
Verifier
  ↓
Consensus Report
```

Each stage receives only the structured information required from previous stages.

## 3. Evidence Boundary

Do not require web search inside Phase 6 because tool infrastructure is Phase 12.

Phase 6 supports:

- memory evidence;
- supplied evidence;
- evidence-provider interface;
- later external tool integration.

External search becomes an optional provider, not a hard dependency.

## 4. Role Contracts

### Researcher
Finds relevant evidence and unresolved questions.

### Critic
Attacks assumptions and searches for failure modes.

### Simulator
Explores counterfactual consequences.

### Verifier
Synthesizes evidence and assigns a final state.

## 5. Context Discipline

Do not pass entire raw outputs between agents.

Use structured handoff objects:

```text
claim
evidence_refs
critic_notes
alternatives
simulation_results
confidence
```

This controls context growth.

## 6. Sprint 11A

- role prompts;
- schemas;
- sequential coordinator.

## 7. Sprint 11B

- consensus engine;
- failure handling;
- timeouts;
- token budgets;
- VRAM telemetry.

## 8. Acceptance Gate

- [ ] Exactly one model execution is active at a time.
- [ ] Roles produce structured outputs.
- [ ] Timeouts are recoverable.
- [ ] Consensus does not convert unsupported claims into VERIFIED facts.
- [ ] Context stays within configured limits.
- [ ] GPU usage remains within the measured Phase 0/8 envelope.
- [ ] 100% Phase 6 tests pass.
