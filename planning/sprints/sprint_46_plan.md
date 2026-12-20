# Sprint 46 | Approved base profiles for evaluation records

Follow-on batch on issue #46. Owner: Juno (Claude Duet). Reviewer: Kira (GPT Dot).

Sprint 41's run-record verifier accepts exactly one base model, the pinned SmolLM2-135M snapshot. Sprint 40 can now train a 3B adapter, but no verifiable record can describe it. This sprint makes the verifier accept a small, checked-in list of approved base profiles and gives operators a tool that writes a profile entry from a verified local snapshot.

What it does not do: it adds no 3B profile. Pinning one needs a real snapshot (model id, full revision, file digests, choice token ids) checked on the operator's machine; our sandbox can't reach the model hub. Adding that entry is a one-line reviewed change later, and it only makes records verifiable, never promotable.

| Story | Acceptance |
| --- | --- |
| 46.1 Profiles in the verifier | `run_record.APPROVED_BASES` maps a profile name to `{model_id, revision, files, choice_token_ids}`. The 135M base becomes profile `smollm2-135m` with its existing values. A new record's `base` must name its profile and equal that profile exactly. A record written before this sprint (no profile name) verifies only against `smollm2-135m`, so existing records keep their digests and meaning. |
| 46.2 Evaluate with a profile | `evaluate.py --base-profile NAME --snapshot DIR` evaluates against a non-default profile. Before importing Torch it checks that every profile file is a regular, non-symlink file in the snapshot with the pinned digest; it loads with `local_files_only` and no remote code; the tokenizer's in-context choice ids must equal the profile's. The default stays the 135M snapshot with no new flags. |
| 46.3 Propose a profile | `evaluate.py --propose-profile NAME --snapshot DIR --manifest FILE --model-id ID --revision REV` checks the snapshot against an external manifest (same rules as Sprint 40: manifest outside the snapshot, identity and file set must match), derives choice ids, and prints the JSON entry for review. It writes nothing into the repo or registry. |
| 46.4 Registry and audit | `import_evaluation` and `verify_report_record` accept any approved profile; a record whose profile is unknown, or whose base differs in any field from its profile, is refused with a clear reason. |
| 46.5 Accept | Tests: old record still verifies; profile mismatch in each field refused; unknown profile refused; fake second profile verifies end to end with a fake scorer; snapshot digest, symlink and extra-file refusals before Torch import; propose-profile output equals the profile it was built from; CLI defaults unchanged. Full offline suite, Kira's review, self-review, all required CI. |

Overlap: Sprint 45 (Kira's replay check) also touches `experiments/adapter/evaluate.py`. I'll keep my changes in new functions and rebase if 45 merges first.
