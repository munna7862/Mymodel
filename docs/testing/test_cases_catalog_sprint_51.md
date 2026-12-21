# Sprint 51 regression cases

1. Replace a lock during owner inspection. The live replacement must survive.
2. Try pointer repair against missing and empty registries. Preserve the pointer.
3. Interrupt promotion and attempt rollback to the archived target. Reject it.
4. Fail each rollback write. Preserve the old champion on failure and require only two manifest saves on success.
5. Mix a numeric UUID with a card between dashes. Scrub only the card.
6. Simulate missing battery telemetry. Return RAM metrics and defer AC-required work.
7. Reject damaged recovery records without changing either file. Recover a valid interrupted rollback.
8. Separate UUIDs from numeric prefixes and neighboring card numbers, including multiline citations.
9. Check idle starts and running jobs with optional AC, missing sensors and enabled or disabled battery thresholds.
