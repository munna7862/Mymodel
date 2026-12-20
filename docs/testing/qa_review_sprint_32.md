# Sprint 32 acceptance report

## Retrieval comparison

Run `uv run --offline --locked python -m pytest -q -s tests/integration/test_verified_recall.py -k semantic_benchmark` with the locked environment available. The same ten verified claims compete on every question. A case passes only when the complete ordered list equals the expected list, including abstentions.

| Labelled questions | Sprint 31 at 3505653 | Sprint 32 at 19bad08 |
| --- | ---: | ---: |
| Different wording | 0/9 | 9/9 |
| Direct matches | 3/3 | 3/3 |
| Correct abstentions | 7/8 | 8/8 |
| Total | 10/20 | 20/20 |

The earlier matcher supplied Jupiter evidence for a Mars question. The new matcher requires coverage of all retained topic terms. The vocabulary was developed against this small fixture, so these results do not estimate general language understanding.

A separate local check paired eight additional questions with eight near misses. All 16 passed. Examples include *processor cores* versus *GPU cores* for a CPU claim, *offshore renewable energy* versus *offshore solar energy* for wind power, and *SPO penguins* versus *SPO bears* for Southern Polar Observatory.

## Review and product acceptance

Independent technical and security reviews approved 19bad08. Follow-up cases cover wrong subjects, literal labels for partial phrases, short aliases inside words and conflicting acronym forms across capitalization. The reviewer also checked that tampering could neither supply a claim nor create a false conflict. The [tracker](../../task.md) records the handoffs.

In local Chrome with a temporary database, *Cars and petrol* displayed the original *Automobiles can consume gasoline* claim with **Concept match**, two dated sources and no overflow. The browser used HTTP fallback. Separate integration tests checked WebSocket completion metadata, JSON, SSE, CLI and opt-out. Generation used a mock provider. No live model quality or GPU claims are made.

## Regression

- All 44 verified recall tests passed, including 14 additions.
- `node --test tests/ui/chat_console.test.mjs`, the chat module syntax check and Git whitespace check passed.
- The locked Windows suite ran with `uv run --offline --locked python -m pytest -q -m "not hardware"`. 778 tests passed, eight hardware tests were excluded and five deprecation warnings remain.
