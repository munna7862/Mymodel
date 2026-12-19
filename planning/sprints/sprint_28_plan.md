# Sprint 28 — NOVA reliability fixes

Follow-up to the [engineering review](../../docs/reviews/nova-review-0d70ed6.md). Pull forward the reproducible recovery and mission defects alongside the installation work. Keep experiments with trained weights and automated promotion separate.

| Story | Acceptance criteria |
| --- | --- |
| 28.1 As a contributor I can start NOVA from a clean checkout. | Locked sync installs runtime and test dependencies. A mock CLI smoke test and non-hardware suite run in CI. |
| 28.2 As a workspace owner I can undo a failed plan safely. | Both passes share the same roots and exclusions. Preserve unreadable, unchanged and out-of-scope files. Report failed writes. |
| 28.3 As an operator I can restore memory after a failure. | Validate staged SQLite contents. Refuse unsafe restores. Preserve the original if replacement fails. |
| 28.4 As a researcher I can trust mission status. | Enforce limits, dry runs and cancellation. Reject unsupported approvals explicitly. Surface failures and publish only written reports. |
| 28.5 As a researcher I can distinguish evidence from generated content. | Identify unverified answers, avoid invented confidence and use the selected provider for the server. |
| 28.6 As a dashboard user I can distinguish measured state from samples. | Show stored graph data, identify simulated runs and avoid invented measurements. |

## Test catalog

Use the nine cases in the review's regression matrix. Also check unreadable baselines, partial recovery, invalid SQLite files, active journals, cancellation during synthesis, report write errors, empty graphs, absent hardware and idle training. Use disposable directories and mock providers. Run the full non-hardware suite in a clean locked environment before review.
