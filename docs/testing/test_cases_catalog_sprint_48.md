# Sprint 48 Test Cases Catalog — Base-Profile & NF4 Replay

| ID | Story | Test Case | Expected Result |
| --- | --- | --- | --- |
| TC-48-01 | 48.1–48.3 | Profiled record replay with and without adapter | Exit `0`, `status == "match"`, returns `base_profile` and `quantization: None`; `torch_scorer` called with `base_dir=snapshot, files=...`. |
| TC-48-02 | 48.2 | Profiled record missing `--snapshot` | Exit `2`, refused before model load. |
| TC-48-03 | 48.2 | Legacy 135M record with `--snapshot` or `--nf4`, and normal legacy replay | `--snapshot` and `--nf4` refused (exit `2`); default legacy replay returns exit `0` with `base_profile == "smollm2-135m"`. |
| TC-48-04 | 48.2 | Tampered, extra, or missing snapshot file before scoring | Exit `2`, refused before scoring. |
| TC-48-05 | 48.2 | Snapshot modified during scoring | Exit `2`, refused after scoring. |
| TC-48-06 | 48.1 | Withdrawn profile or harness/verifier disagreement | Exit `2`, refused before scoring. |
| TC-48-07 | 48.3 | Wrong choice tokens and mismatch reporting | Wrong tokens exit `2`; differing predictions exit `1` with per-ID mismatch and margin. |
| TC-48-08 | 48.4 | NF4 `qwen2.5-3b` record with `--snapshot --nf4` (base-only & adapter) | Exit `0`, uses `nf4.load` (never `torch_scorer`), reports `base_profile == "qwen2.5-3b"` and `quantization == "nf4_double_fp16"`, writes zero files. |
| TC-48-09 | 48.4 | NF4 record missing `--nf4` and non-NF4 record with `--nf4` | Both refused (exit `2`) before model load. |
| TC-48-10 | 48.4 | `nf4.Refused` during `load()` or final `guard()` | Exit `2`, `status == "refused"`, reason starts with `"NF4 replay refused:"`. |
| TC-48-11 | 48.4 | Adapter changed during NF4 scoring | Exit `2`, refused after scoring. |
| TC-48-12 | 48.5 | Full non-hardware suite including Sprint 49 AST isolation guard | Zero failures, zero cross-test-module imports. |
