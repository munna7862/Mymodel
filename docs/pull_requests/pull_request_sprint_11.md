# Pull Request: Sprint 11 — Sequential Cognitive Roles (Phase 6)

## Branch: `feature/sprint-11-sequential-cognitive-roles` $\rightarrow$ `main`

### Summary of Changes
Sprint 11 implements the multi-agent cognitive role architecture for Project NOVA, featuring four specialized cognitive personas executing sequentially on a single local model provider:

1. **Role Contracts & Behavioral Specialization (`src/nova/agents/`)**:
   - **Researcher (`researcher.py`)**: Sub-question decomposition and abstract evidence retrieval via `EvidenceProvider` protocol.
   - **Critic (`critic.py`)**: Dialectical assumption attacking, counterexample discovery, vulnerability scoring.
   - **Simulator (`simulator.py`)**: Bounded counterfactual consequence exploration ($N \le 2$, steps $\le 3$).
   - **Verifier (`verifier.py`)**: Multi-perspective synthesis with strict **Anti-Consensus Firewall** blocking unsupported claims from becoming `VERIFIED`.
2. **Structured Compact Handoffs (`schemas.py`)**:
   - Compact `CognitiveHandoff` payload transferring claims, evidence citations, critic objections, alternatives, simulation outcomes, and cumulative confidence without unbounded raw prompt bloat.
3. **Single-Model Resource Control & Concurrency Locking (`coordinator.py`)**:
   - `SequentialCognitiveCoordinator` enforces single-model sequential lock via `asyncio.Lock()`, preventing GPU VRAM thrashing on local hardware.
   - Captures hardware and execution telemetry (`RoleExecutionTelemetry`).

---

### Verification & Quality Gate
- **Unit & Integration Suite:** 19/19 new test scenarios passed (`tests/unit/test_multi_agent_roles.py`).
- **Regression Suite:** 239 passed, 0 failed, 7 skipped across the complete project test suite.
- **Security Audit:** Zero vulnerabilities detected, prompt injection defenses and epistemic firewalls verified (`docs/security/security_audit_sprint_11.md`).
- **Product Owner Review:** Approved and signed off for release (`docs/product/po_acceptance_review_sprint_11.md`).

---

### Multi-Persona Sign-Off Matrix
- [x] **Scrum Master**: Sprint planning & task breakdown verified.
- [x] **SDET Architect**: Pre-dev test cases catalog & 100% green test suite.
- [x] **Dev Architect / Senior SDE**: Modular architecture & strict type safety.
- [x] **Security & AI Safety Officer**: OWASP & prompt injection security sign-off.
- [x] **Product Owner**: User stories & acceptance criteria sign-off.
- [x] **DevOps Engineer**: Clean git commit history & PR artifact packaging.
