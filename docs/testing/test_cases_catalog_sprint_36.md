# Sprint 36 tests

- Confirm held-out questions are disjoint and labels balanced across first source, second source and insufficient evidence. Test scoring with both successful and regressed candidates.
- Reject missing or excessive telemetry, battery power, low memory, concurrent execution and existing output. Failures must not publish a candidate.
- Run a real single-device training trial with pinned safetensors. Verify changed low-rank tensors and identical decisions after reload. Compare paired metrics and retain degraded results.
- Re-run the offline suite without installing training dependencies into the application. Require independent review and CI.
