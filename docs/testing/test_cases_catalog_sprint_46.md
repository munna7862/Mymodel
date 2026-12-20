# Sprint 46 acceptance cases

All in `tests/unit/test_sprint_46_base_profiles.py`. The second base in these tests is made up (`Example/Fake-3B`); no real 3B revision, digest or token id is pinned anywhere.

- The evaluator's and verifier's profile tables are equal, and the 135M profile equals Sprint 41's pinned base and the pilot's pinned files.
- A Sprint 41-form record still verifies, as the 135M profile. The 135M base in profile form is refused, and the evaluator refuses `--base-profile smollm2-135m`.
- A record for a second approved profile verifies, imports into the registry and passes the audit.
- Any change to model id, revision, a file digest, the file set, the choice ids or an extra field is refused; so is an unknown or non-string profile name, and a legacy-form base carrying another profile's values.
- A profile withdrawn after import fails the registry audit.
- The evaluator refuses choice ids that differ from the profile.
- The snapshot is checked (exact file set, regular files, digests) before torch or transformers is imported.
- `--propose-profile` lists every sealed file and the tokenizer's ids and writes nothing. Sealed but disallowed snapshots (code file, pickle weights, `auto_map`, another architecture, outside the 3B envelope, broken shard index), bad manifests, tampered or extra files and a manifest inside the snapshot are refused before the tokenizer runs; a snapshot changed while the tokenizer read it is refused.
- A new record inside a supplied snapshot (directly, in new subfolders, or through a link) is refused. A base changed during scoring is not published; an unchanged profile run publishes a record that verifies.
- CLI argument rules for evaluating and proposing.
