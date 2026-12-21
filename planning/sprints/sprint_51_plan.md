# Sprint 51 — Recovery and training safeguards

- Operators need stale-lock cleanup to preserve a replacement worker's lock.
- Registry repair must preserve an existing pointer when the manifest is missing or empty. Rollback must reject interrupted candidates and commit history with the pointer switch.
- Training data must retain UUIDs and redact dash-adjacent cards.
- Dashboard telemetry must survive unavailable battery sensors. AC-required jobs must defer when power cannot be established.
- Run the non-hardware suite and chat test. A separate CUDA trial requires local weights, manifest and a supported GPU. Never activate a trial adapter.

## PR 58 follow-up

Reject inconsistent activation journals before pointer or manifest writes. Preserve UUIDs across numeric prefixes. Apply configured battery limits when AC is optional and telemetry fails.
