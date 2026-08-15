# Sprint 19: Capability-Based Sandboxed Tools & Embodiment Interfaces

## Sprint Metadata
- **Phase:** Phase 12 (Sandboxed Tools & Embodiment)
- **Sprint Goal:** Introduce audited local capabilities with default-deny permissions and future embodiment interfaces.

## User Stories & Acceptance Criteria

### Story 19.1: Capability-Based Tool Registry
Each tool declares required capabilities, for example:

```text
workspace.read
workspace.write
workspace.execute_python
workspace.execute_tests
network.search
network.http
system.power
```

Default-deny.

Command blocklists remain a secondary defense, not the primary security boundary.

### Story 19.2: Filesystem Safety
Enforce:
- canonical path resolution;
- workspace boundaries;
- `..` traversal protection;
- symlink/junction escape protection;
- file-size/time limits.

### Story 19.3: Shell Safety
Use:
- explicit executable policy;
- restricted working directory;
- timeout;
- output truncation;
- filtered environment;
- audit record.

### Story 19.4: Network Safety
Network access is disabled unless an explicit capability is granted.

Search is a separate capability from arbitrary HTTP.

### Story 19.5: Future Embodiment
Define interfaces only:

```text
VisionProvider
AudioProvider
SensorProvider
ActuatorProvider
```

No physical actuator side effects in this sprint.

## Dev Deliverables
- `src/nova/tools/registry.py`
- `src/nova/tools/filesystem.py`
- `src/nova/tools/shell.py`
- `src/nova/tools/policy.py`
- `src/nova/tools/web.py`
- `src/nova/embodiment/interfaces.py`
- `data/security/tool_audit.log`
- `tests/unit/test_sandboxed_tools.py`

## Definition of Done
- [ ] Unauthorized capabilities are denied.
- [ ] Workspace escape attempts fail.
- [ ] Traversal/link escape tests pass.
- [ ] Shell execution is bounded.
- [ ] Network is denied unless explicitly permitted.
- [ ] Audit records include request, capability, decision, execution result and timestamp.
- [ ] Embodiment interfaces have no physical side effects.
- [ ] 100% green test report.
