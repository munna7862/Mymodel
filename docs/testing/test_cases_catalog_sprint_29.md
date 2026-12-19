# Sprint 29 test catalogue

| Scenario | Required result |
| --- | --- |
| Multiple sentences, bullets, decimals, trailing references | Claim-local citation IDs and exact quotes with stable source order |
| Unknown ID, malformed link, wrong passage, partial statement, missing citation | No verification or promotion |
| Missing, stale, future or risky metadata, same publisher, copied documents | Explain exclusion or collapse duplicate support |
| Opposite polarity or conflicting number in any retrieved passage | Flag conflict, retry at most once and retain history |
| Labelled single and mixed examples | Compare actual verdicts and verified fraction against checked-in labels |
| Real SQLite retrieval plus scripted provider | Persist verified claims and provenance only, enforce training gate |
| Mock, no evidence, provider failure or stopped job | No learning side effects |
| CLI, dashboard and Markdown output | Show trustworthy status and traceable citations, render untrusted text safely |
| Regression | Run all non-hardware tests, dashboard syntax and CI checks |
