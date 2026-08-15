# Sprint 09: Dream Generator & Simulation Isolation

## Sprint Metadata
- **Phase:** Phase 5 (Dream & Simulation Engine)
- **Sprint Goal:** Build bounded counterfactual simulation with database-level isolation.

## User Stories & Acceptance Criteria

### Story 9.1: Dream Scenario Generator
Generate bounded what-if scenarios from selected memory concepts and novelty seeds.

Initial generation budget:
`max_tokens = 3000`

Every dream record must contain:
- `is_simulation = true`
- `status = SIMULATION`
- `dream_id`
- parent memory references.

### Story 9.2: Isolation Guardrails
Normal factual retrieval excludes simulations by default.

The storage layer must prevent a simulation from being written directly as `VERIFIED`.

## Dev Deliverables
- `src/nova/dreams/generator.py`
- `src/nova/dreams/simulator.py`
- `src/nova/memory/isolation.py`
- `tests/unit/test_dream_isolation.py`

## Definition of Done
- [ ] Dream generation is bounded.
- [ ] 100% dream records carry simulation metadata.
- [ ] Factual retrieval excludes dreams by default.
- [ ] Database tests prevent simulation-to-verified contamination.
- [ ] 100% isolation tests pass.
