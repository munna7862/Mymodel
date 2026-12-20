# Sprint 43 acceptance cases

All in `tests/unit/test_sprint_43_opt_in_learning.py`, offline, with the existing simulated trainer.

- No consent: `DISABLED`, the governor is never asked, nothing is registered or written to the ledger. Malformed files (bad JSON, empty object, partial fields) are off.
- Expired, not yet active, revoked and longer-than-7-days consents are off with their reason. Expiry is exclusive at the exact instant.
- Grants over 7 days or without a name are refused; each grant and revocation increases the version, and a new grant gets a new id.
- A missing or tampered held-out benchmark turns learning off.
- A consented cycle completes, records consent id and version, writes a claim and an outcome line with lineage hashes and no sample text.
- Out-of-scope sources and synthetic samples are dropped and counted. A sample naming a held-out entity is dropped and its lineage hash is absent.
- Revocation between curation and training aborts with no claim and no candidate. A new grant mid-training stops at the next checkpoint and registers nothing. Revocation after the final step registers nothing and the ledger says so.
- With a cap of one, a restarted scheduler is refused; a failed run still counts; a claim older than 24 hours doesn't count; eight concurrent claims against a cap of two give exactly two.
- A second scheduler while one runs is refused as busy. A resume after revocation is `DISABLED` and registers nothing.
- The scheduler and gate import no registry, promotion or network module and contain no promote call.
- `enable` without a typed yes writes nothing; more than 7 days is refused; `status --json` reports the consent and creates no files; `disable` turns learning off.
- Existing scheduler and idle-loop tests use a `learning_consented` fixture; resumed datasets carry their source type and lineage hash.
- Review fixes: resume under a new grant and resume without a provenance record are refused; resumed rows that weren't inputs of the paused run are dropped; a revoke issued during registration waits until registration ends; concurrent grants and revokes leave one valid consent with no staging or lock files; a failing outcome write still clears the running marker.
