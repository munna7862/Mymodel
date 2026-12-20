# Sprint 31 | Long-term memory and conversational recall

Build on merged Sprint 30. Use the existing SQLite records and inference model. Recall must work offline on the current laptop without extra model downloads or paid services.

| Story | Acceptance |
| --- | --- |
| 31.1 As a returning user I can ask about prior research | After restart, retrieve relevant, active, verified research with intact provenance. Rank by topical overlap and freshness, deduplicate and limit context. Support short follow-up questions using recent user context. |
| 31.2 As a reader I can tell when evidence needs updating | Preserve Sprint 29 support checks. Withhold expired, changed, unsafe and conflicting conclusions, indicate why a new mission is needed, and pick up fresh records without restarting. No implicit web calls. |
| 31.3 As a chat user I get consistent results | Share recall across CLI, JSON, SSE and WebSocket chat and the dashboard. Display the supplied claims, source URLs and evidence dates separately from generated text. Preserve ordinary no-match chat and cancellation. |
| 31.4 As an operator I control what crosses boundaries | Keep prior chat transcripts and simulated or retired records out of factual context. Delimit memories as untrusted data. Offer recall opt-out, avoid cross-origin browser disclosure and keep research mission prompts independent of chat recall. |
| 31.5 As a maintainer I can verify behavior | Test real mission writes, restart, selection, stale and conflicting data, failure behavior and UI controls. Require independent technical and security review, non-hardware regression, dashboard checks and CI on a separate PR for human merge. |

This sprint focuses on verified research recall. It does not start training, persist new personal profiles or silently refresh sources over the network.
