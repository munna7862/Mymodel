# Sprint 29 | Evidence-based research

Build on Sprint 28 offline retrieval. Run on the current 6 GB GPU / 16 GB machine without paid services, extra models or live web calls.

| Story | Acceptance |
| --- | --- |
| 29.1 As a reader I can inspect each claim | Extract individual statements with stable citation IDs, quote the matching local passages and reject unsupported or invented references. Keep uncertain statements separate. |
| 29.2 As a researcher I can judge the evidence | Explain freshness (ingestion time), risk, origin and duplication. Require two eligible independent sources for each verified statement. Missing metadata fails closed. |
| 29.3 As a reader I can see disagreements | Check even uncited passages for conflicts. Allow one revision, verify again and retain the original conflicts. Report the fraction of verified claims and check scores against labelled examples. |
| 29.4 As an operator I can trust memory and dataset selection | Persist only verified conclusions with source provenance atomically. Exclude unsupported, conflicting and simulated findings from training even with relaxed gates. No automatic training. |
| 29.5 As a user I can audit a mission | Show verification, citations, evidence and limitations in CLI, API, saved report and dashboard. Preserve cancellation and honest simulation labels. |

Require independent review, local regression and integration coverage, dashboard checks and green GitHub CI on a separate PR. Human merge. Live search, conversational recall and model tuning remain separate work.
