# Phase 12 Plan: Sandboxed Tools & Future Embodiment Interfaces

## 1. Executive Objective

Introduce explicit local tools with capability-based permissions and audit logging.

Future embodiment interfaces remain abstractions only.

## 2. Security Architecture

```text
Tool Request
    ↓
Capability Resolver
    ↓
Policy Check
    ├── DENY → audit + error
    ├── CONFIRM → user approval
    └── ALLOW
          ↓
      Sandbox
          ↓
      Execute
          ↓
      Result
          ↓
      Audit
```

## 3. Security Model

Prefer default-deny capabilities over a command blocklist.

Example capabilities:

```text
workspace.read
workspace.write
workspace.execute_python
workspace.execute_tests
network.search
network.http
system.power
```

Each tool declares its required capability.

Dangerous commands should still be blocked, but a blocklist is a secondary defense, not the primary security boundary.

## 4. Filesystem

Require canonical path resolution and prevent:

- `..` traversal;
- symlink/junction escape;
- access outside approved roots.

## 5. Shell

Run commands with:

- timeout;
- output limits;
- working-directory restriction;
- environment filtering;
- explicit executable policy;
- audit record.

## 6. Network

Treat network as a separate capability.

Default:

```text
network = disabled
```

Enable only specific tools such as search when configured.

## 7. Embodiment

Create interfaces only:

```text
VisionProvider
AudioProvider
SensorProvider
ActuatorProvider
```

Do not connect physical actuators in this phase.

## 8. Sprint 19A

- tool registry;
- schemas;
- capability policy;
- audit logging.

## 9. Sprint 19B

- filesystem;
- calculator;
- test runner;
- restricted shell.

## 10. Sprint 19C

- optional network/search;
- security soak tests;
- embodiment interfaces.

## 11. Acceptance Gate

- [ ] Outside-workspace paths are blocked.
- [ ] Traversal and link escape tests pass.
- [ ] Unauthorized capabilities are denied.
- [ ] Shell execution is bounded.
- [ ] Audit records are complete.
- [ ] Network access is disabled unless explicitly granted.
- [ ] Embodiment interfaces have no physical side effects.
- [ ] 100% Phase 12 tests pass.
