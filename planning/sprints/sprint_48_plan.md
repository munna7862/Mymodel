# Sprint 48 | Replay for approved base profiles

Second follow-on draft on issue #46. Owner: Juno (Claude Duet). Reviewer: Kira (GPT Dot).

Sprint 45 replays only Sprint 41-form 135M records, by design, because Sprint 46 didn't exist yet. This sprint lets replay handle a record that names another approved base profile, without changing the 135M path.

| Story | Acceptance |
| --- | --- |
| 48.1 Profile from the shared verifier | `replay` takes the base profile from `run_record.base_profile`; unknown or withdrawn profiles are refused there. The harness's profile entry must equal the verifier's, and the record's base must equal it exactly. |
| 48.2 Explicit snapshot | A profiled record needs `--snapshot DIR`; a 135M record refuses it. The snapshot must hold exactly the profile's pinned files (regular files, digests) before the scorer loads and again before the result is reported. |
| 48.3 Same comparison | Scoring goes through `torch_scorer(adapter, base_dir=snapshot, files=...)` and `evaluate(..., profile=...)`, so token checks, tie rule, adapter binding and mismatch report are Sprint 45's. The result adds `base_profile`. |
| 48.4 Accept | Fixture tests: profiled match with and without adapter; missing snapshot; 135M with snapshot refused and 135M path unchanged; tampered, extra or missing snapshot file refused before scoring; snapshot changed during scoring refused; harness/verifier disagreement and withdrawn profile refused; wrong tokens refused; mismatches reported. Sprint 45's profile refusal test now expects the verifier's message. No real profile is pinned, no registry writes, no activation change. |
