# Sprint 34 | Autonomous knowledge maintenance

| Story | Acceptance |
| --- | --- |
| 34.1 Detect gaps | Preview verified research due for review without writes or generation. Rank unresolved disputes, changed sources and aged evidence by urgency, importance and age. Deduplicate topics, exclude simulations and untrusted records. |
| 34.2 Schedule work | Run one cycle or periodically while the worker is running. Opt in explicitly. Enforce a configurable interval, cooldown, per-cycle and rolling daily attempt limits, step and time budgets. Avoid duplicate workers and preserve attempts across restarts. |
| 34.3 Protect users | Use the existing idle and hardware governor before and during work. Stop on activity or shutdown. Keep autonomous generation local and web research manual. Reuse Sprint 33 verification, versioning and dispute rules. |
| 34.4 Report results | Show due topics and recent outcomes locally, including corrections, reconfirmations, disagreements, failures and resource deferrals. Keep history bounded and avoid exposing private goals through public APIs. |
| 34.5 Verify | Test real file-backed refresh, periodic behavior, interruption, budgets, restart, access boundaries and dashboard. Independent technical and security reviews, non-hardware regression and green PR checks precede human merge. |
