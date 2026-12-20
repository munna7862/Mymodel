# Sprint 37 | What the adapter learned

**Keep the adapter experimental.** It learned to match an unfamiliar port name across two sources and abstain when the name was missing. When both sources named the port and the answer depended on the property, it always picked B. The improvement is real on the original task but insufficient for general research use.

[Plan](../../planning/sprints/sprint_37_plan.md) · [Tests](test_cases_catalog_sprint_37.md) · [Primary results](../../reports/sprint_37_learning.json) · [Transfer checks](../../reports/sprint_37_transfer.json) · [Reproduction](../../experiments/adapter/README.md)

## Diagnosis

The pinned Sprint 36 model and saved adapter reproduced all 18 A decisions. The three answer tokens were distinct (330, 389, 442) and training completions matched the prompt boundary. Mean choice probabilities are conditional on A, B and N. The average margin is the top logit minus the runner-up.

| Original questions | A | B | Neither | Mean margin |
| --- | ---: | ---: | ---: | ---: |
| Base | 64.69% | 24.16% | 11.15% | 0.989 |
| Sprint 36 | 64.23% | 20.12% | 15.65% | 1.161 |

The old adapter changed the distribution while preserving the first-position preference. Sprint 37 changed several factors together, including balanced counterfactual batches, training volume, LoRA capacity and a loss aligned with the three choices. The comparison isolates layer depth between the two new configurations. It cannot attribute improvement to any single change from Sprint 36.

## Selection and evaluation

The 18-example memorization check reached 7, 7, 15 and 18 correct at steps 12, 24, 36 and 48. This established trainability. The main trials started again from the frozen SmolLM2-135M-Instruct base.

| Adapted layers | Parameters | Validation | Peak gradient norm before clipping | Nonzero effective updates |
| --- | ---: | ---: | ---: | ---: |
| Upper 12 | 184,320 | 300/300 | 69.78 | 24/24 |
| All 30 | 460,800 | 300/300 | 35.86 | 60/60 |

Both achieved perfect paired validation, so the first configuration won by the predefined tie-break. Reload reproduced its validation decisions. The CPU verifier inspected scaled matrix products separately from the B-matrix norms in the training report.

| Held-out metric | Frozen base | Upper 12 |
| --- | ---: | ---: |
| Accuracy | 168/504 | 504/504 |
| Correct among answerable | 168/336 | 336/336 |
| Correct abstentions | 0/168 | 168/168 |
| Consistent after reversal | 0/252 | 252/252 |
| Correct in both orders | 0/252 | 252/252 |

The base always selected A. The selected adapter gained 336 correct decisions and lost none. There were 84 independent synthetic families with six related prompts each. This benchmark rewards matching the identifier. It does not establish general reading comprehension.

## Additional tests after selection

After observing the primary results we froze the winner and defined separate probes. They share 30 new families, with no retraining or reselection. Each row has 120 answerable prompts and 60 requiring abstention.

| Variation | Base | Adapter | Correct in both orders | Correct abstentions |
| --- | ---: | ---: | ---: | ---: |
| Five-digit identifiers | 60/180 | 180/180 | 90/90 | 60/60 |
| Reworded questions on those identifiers | 60/180 | 179/180 | 89/90 | 59/60 |
| Same port, different property | 60/180 | 60/180 | 0/90 | 0/60 |

The last set replaces each irrelevant source with a statement about employees at the queried port. On unanswered cases both statements concern employees. Always selecting B indicates position bias persists when matching a name cannot resolve the question. The next training set should include the same entity with different properties and queries that switch the requested property. Reserve new families and wording for evaluation.

## Operational record

Two earlier attempts stopped under the resource guard before held-out scoring. The first did not capture the exact pressure reading. The second measured 4,061 MiB available RAM against a 4,096 MiB floor. Neither published a candidate. The Windows worker now releases its own idle pages between model loads. Thresholds stayed unchanged.

The completed primary trial ran for 260.89 seconds after setup on an RTX 3050 laptop with 6 GiB. Across 932 samples it reached 50 °C, with minimum free RAM of 4,734 MiB and free VRAM of 4,371 MiB. PyTorch peak reservation was 580 MiB. All weights remain in ignored local folders. No production model or user data was involved.

## Acceptance gates

The independent Dev Architect and Security Officer approved `d6324f2` after verifying the reported results and artifact hashes. The strict locked offline suite passed 845 tests with eight hardware exclusions and six deprecation warnings. The GPU experiments ran separately. Product acceptance covers the diagnostics and measured evidence. Deployment is excluded.
