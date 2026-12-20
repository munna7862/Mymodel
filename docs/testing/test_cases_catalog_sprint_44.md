# Sprint 44 acceptance cases

All in `tests/unit/test_sprint_44_lock_doctor.py`.

- A lock held by this process is live and never cleared. An owner that can't be inspected (access denied) is unverifiable and kept. An incomplete stamp (missing or non-finite start time, non-positive pid, empty host) has no owner record and is kept. A lock whose pid has exited is stale and cleared. A lock naming this process's pid with a different start time is stale (pid reuse).
- Empty, plain-pid, malformed and wrong-typed lock files are reported as having no owner record and are left in place. A lock from another host is left in place. A missing lock is free.
- The registry mutation lock and the ledger's running marker carry owner records with their purpose.
- A crashed registry lock blocks a rollback with a message naming the doctor; `nova doctor locks` reports it without touching it; `--fix` clears it.
- `--fix` leaves a lock without an owner record in place and exits non-zero.
- `nova doctor repair-pointer` restores a deleted pointer and the registry opens normally afterwards.
- A stale running marker blocks a learning cycle with a message naming the doctor.
- A running doctor's guard makes a second `--fix` report `doctor_busy` and leave the lock; a lock taken by a new owner after a clear is live and kept; four concurrent doctors racing a worker never remove the worker's new lock.
