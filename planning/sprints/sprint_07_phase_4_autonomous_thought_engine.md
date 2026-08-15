# Sprint 07: Autonomous Thought Engine & Structured Cycles

## Sprint Metadata
* **Phase:** Phase 4 (Autonomous Thought Engine)
* **Sprint Goal:** Build the background thought generator that executes bounded, structured cognitive cycles without recursive token degradation or infinite loops.

---

## User Stories & Acceptance Criteria

### Story 7.1: Structured Thought Cycle
* **As an** Autonomous Agent,
* **I want to** explore unresolved questions through structured thought steps:
  $$\text{Seed} \rightarrow \text{Retrieve Memory} \rightarrow \text{Hypothesis} \rightarrow \text{Alternative} \rightarrow \text{Next Question}$$
* **So that** thinking generates progressive insights rather than circular hallucinations.
* **Acceptance Criteria:**
  1. Each thought cycle produces a structured record with confidence and status.
  2. Thought records persist to `thoughts/` table in SQLite.

### Story 7.2: Circuit Breakers & Token Budgets
* **As a** Safety Governor,
* **I want to** enforce hard limits on thought executions (`max_cycles: 5`, `max_tokens: 4000`),
* **So that** background processes never run away or consume excessive system resources.

---

## Dev Deliverables & File Changes
* `src/nova/agent/thought_engine.py`: Structured thought cycle runner.
* `src/nova/memory/thought_models.py`: Pydantic thought schemas.
* `tests/unit/test_thought_engine.py`: Bounded cycle execution and budget limit tests.

---

## Definition of Done (DoD)
- [ ] Structured thought cycles complete successfully within token budget.
- [ ] Circuit breakers stop divergent or runaway thoughts.
- [ ] 100% test pass rate.
