# Sprint 42 acceptance cases

All cases are in `tests/unit/test_sprint_42_promotion_controls.py` unless noted. They run offline with in-memory reports and temporary registries.

- Good evidence on a CUDA device still promotes.
- Each critical dimension missing from either report gives `INCONCLUSIVE` with a reason naming the dimension and side (6 cases).
- Zero, negative, NaN or infinite durations on either side give `INCONCLUSIVE` (5 cases). A hard fail still wins over missing evidence.
- Mismatched report benchmark hashes, report names that differ from the comparison, a candidate equal to its champion and a non-finite delta raise `InvalidScorecardError`.
- `None`, empty, `cpu`, `mps` and a CPU label mentioning CUDA all give `INCONCLUSIVE`. The requirement can only be dropped by an explicit policy.
- A forged decision for a candidate with 5 hard fails is refused by the registry's own recomputation. A decision naming another candidate, champion or benchmark is refused. A decision made before the champion changed is refused. The registry policy wins over the caller's.
- Promotion needs a non-empty approver, which is stored in the manifest. Experimental candidates are refused.
- A candidate report that was not produced from the promoted adapter, or a champion report that was not produced from the active adapter, is refused. A recorded hash that doesn't match the files is refused. Changing `adapter_config.json` after evaluation is refused. Symlinks inside an adapter directory are refused.
- No module under `src/nova` other than the registry itself contains a `promote_candidate(` call.
- Fault injection on each write of a promotion (canary mark, journal, pointer, final manifest) and of a rollback (pointer, final manifest): reopening shows the previous champion active in both manifest and pointer, with no successful event recorded. A killed process after the pointer write fails closed on open; `repair_pointer()` restores v1 and archives the candidate.
- Missing adapters, missing or wrong SHA-256 values are refused before any state change. Rollback to a tampered adapter is refused, the active champion stays and a failed event is recorded.
- A rolled-back version is not restored by default; `allow_rolled_back=True` restores it.
- A held lock blocks mutation, and a failed mutation releases the lock. A mismatched or missing pointer fails closed on load, and `repair_pointer()` restores it. A crash-left canary is cleared on the next promotion. The initial champion can only be registered once.
- `tests/unit/test_cli_training_dpo.py`: CLI rollback with `--champion-dir` updates that directory's pointer.
