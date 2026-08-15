# Sprint 11: Sequential Multi-Agent Roles (Researcher, Critic, Simulator, Verifier)

## Sprint Metadata
* **Phase:** Phase 6 (Multi-Agent Cognitive Roles)
* **Sprint Goal:** Implement the 4 specialized cognitive agent roles executed sequentially on the single Dolphin 3B model, strictly preserving the 6GB VRAM limit.

---

## User Stories & Acceptance Criteria

### Story 11.1: Specialized Agent Role Prompts
* **As an** Orchestrator,
* **I want to** configure distinct system prompts and behavioral logic for Researcher, Critic, Simulator, and Verifier,
* **So that** each role evaluates claims from an orthogonal perspective.
* **Acceptance Criteria:**
  1. `Researcher`: Collects supporting facts and literature references.
  2. `Critic`: Identifies logical flaws, weak evidence, and counterexamples.
  3. `Simulator`: Explores edge-case consequences.
  4. `Verifier`: Weighs all inputs and calculates consensus confidence.

### Story 11.2: Sequential Multi-Agent Coordinator
* **As a** Resource Manager,
* **I want to** execute roles sequentially on the single Ollama model context,
* **So that** peak VRAM remains $\le 3.5\text{ GB}$ throughout the multi-agent consensus run.
* **Acceptance Criteria:**
  1. Context is compacted and cleared between role invocations.
  2. Produces final JSON consensus report: `{ claim, status, evidence_score, consensus_level }`.

---

## Dev Deliverables & File Changes
* `src/nova/agents/researcher.py`, `critic.py`, `simulator.py`, `verifier.py`: Role implementations.
* `src/nova/agents/coordinator.py`: Sequential pipeline runner.
* `tests/unit/test_multi_agent_roles.py`: Multi-agent consensus execution and VRAM boundary tests.

---

## Definition of Done (DoD)
- [ ] 4-role sequential pipeline executes and produces valid consensus report.
- [ ] VRAM remains safely within 6GB bounds during multi-agent run.
- [ ] 100% green test suite.
