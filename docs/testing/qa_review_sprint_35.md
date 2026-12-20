# Sprint 35 acceptance report

The [plan](../../planning/sprints/sprint_35_plan.md) and [test catalogue](test_cases_catalog_sprint_35.md) cover permission, gap discovery, scheduled research and reporting. The first tests failed to collect on the merged baseline because the discovery module was missing.

## Product checks

| Check | Observation |
| --- | --- |
| Local suggestions | Two unanswered CLI questions grouped into one suggestion. Opted-out input and assistant text were excluded. The suggestion disappeared after a verified discovery and restart. |
| Permission | Preview created no data directory and issued no search. An unapproved worker issued no web requests. A due topic with matching capitalization and whitespace differences used the operator's wording on the network. |
| Persistence | Two independent matching pages and a completed challenge produced one audited finding. Fresh evidence from the original sources corrected a due claim from 12 to 15 stations. A failed follow-up preserved the old value. |
| Withholding | An empty first search followed by two agreeing fallback results produced no finding. Conflicting aliases, timeouts, failed pages, reduced budgets, unrelated claims and single-source answers also prevented publication. |
| Resource controls | Simulated user activity interrupted a pending request. New workers respected prior charges, cooldown and the rolling web limit. |
| Privacy | API tests rejected cross-origin launch, hid list, detail and stop access, suppressed broadcasts and refused remote and cloud-tagged providers for private handoffs. Worker status omitted question text. |
| Dashboard | Headless Chrome on loopback prepared an editable private question with web and refresh off. The maintenance panel showed two queries, two pages and one discovery without horizontal overflow. |

## Independent review

The Dev Architect and Security Officer approved revision `345b191` after the changes logged in [task.md](../../task.md). The independent reviewer replayed seven offline cases including the empty-first-search regression and a successful publication.

## Scope and limitations

The tests used scripted providers and isolated databases. No public research request, real model inference, persistent worker or hardware benchmark was part of acceptance. Exact quotations, publisher checks, topic overlap and a finite English alias vocabulary cannot establish general factual correctness or detect every contradiction.

## Quality gates

The locked offline suite passed 830 tests with eight hardware tests deselected and six deprecation warnings. Unhandled thread exceptions were treated as failures. Both changed JavaScript modules passed syntax checks, and the Node chat test passed. SDET and product acceptance passed within the scope described above.
