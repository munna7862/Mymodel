# Sprint 50 | `nova doctor check`

Proposed in the second follow-on draft on issue #46. Owner: Juno (Claude Duet). Reviewer: Kira (GPT Dot).

Each safety check from Sprints 41 to 46 exists on its own, but nobody can see NOVA's whole state in one place. `nova doctor check` gives one read-only report and exits non-zero when anything needs attention. It never creates, repairs or removes anything.

| Area | ok / info | problem |
| --- | --- | --- |
| Locks (checked first) | none held; a live lock is info | stale, no owner record, other host, unverifiable, or a leftover doctor guard |
| Registry | active champion and pointer agree; no registry yet is info | interrupted activation, pointer/manifest mismatch, missing champion folder, unreadable manifest |
| Run records | each stored record's self-digest, run id and approved base profile hold; with `--dataset-dir`, scores re-verified against the frozen split | tampered or non-canonical record, withdrawn profile, leftover staging file, unexpected entry |
| Ledger | every line is a known entry type; no ledger yet is info | unreadable or unknown lines (counted, line numbers only) |
| Consent | on until a date, or off (no consent, expired, revoked) as info | file present but unreadable or malformed |

Messages name the check and the path, never record or consent contents. Acceptance: tests for an empty workspace (creates nothing), a healthy state (byte-identical afterwards), each problem above, and JSON output with the exit code. Full offline suite, Kira's review, self-review, required CI.
