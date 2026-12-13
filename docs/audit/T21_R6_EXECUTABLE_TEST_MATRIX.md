# T21 R6 — EXECUTABLE TEST MATRIX

Status: **SPECIFIED — NONE EXECUTED**
No test in this matrix is PASS. All are NOT IMPLEMENTED / NOT EXECUTED.
Implementation authorization: **NONE**

Evidence locations are proposed paths under `docs/audit/T21_R6_EVIDENCE/`.

## Lock and filesystem tests

| ID | Preconditions | Execution steps | Expected result | Failure condition | Evidence |
|---|---|---|---|---|---|
| T-LOCK-19 | Linux host; 0444 lock file; two processes | Open `O_RDONLY`; `flock(LOCK_EX|LOCK_NB)`; start second process; release first | First acquires; second gets `EAGAIN`; release on exit | Second acquires while first holds; `EBADF` on Linux | `lock/readonly.txt` |
| T-LOCK-20 | Two processes, same DB, different CWD | Start both with same DB path | Exactly one lock owner; second exits `SINGLE_INSTANCE_LOCK_HELD` | Both run | `lock/cwd.txt` |
| T-LOCK-21 | Symlink/relative DB paths | Start one with real path, one with symlink/relative | Same `db_id`; one lock owner | Different lock files | `lock/symlink.txt` |
| T-LOCK-22 | `UVE_LOCK_DIR`/config override set | Start two processes with different override values | Override ignored; same lock; one owner | Different locks | `lock/override.txt` |
| T-LOCK-23 | Lock dir owner/mode wrong (e.g. 0777) | Start app | Exit `LOCK_DIR_PERMISSION_DENIED` | Starts | `lock/perms.txt` |
| T-LOCK-24 | First process holds lock | Start second | Exit `SINGLE_INSTANCE_LOCK_HELD`; no SQLite open | Second opens DB | `lock/second.txt` |
| T-LOCK-25 | Process killed while holding | Restart | Kernel releases; new process acquires; no stale lock | Restart blocked | `lock/crash.txt` |
| T-LOCK-26 | ext4 filesystem | Start app | Accepted; SQLite opens | Rejected | `fs/ext4.txt` |
| T-LOCK-27 | NFS/SMB/FUSE/overlay mount | Start app | Exit `UNSUPPORTED_FILESYSTEM` before SQLite | SQLite opens | `fs/unsupported.txt` |
| T-LOCK-28 | `statfs` forced to fail | Start app | Fail closed | Starts | `fs/statfs-fail.txt` |
| T-LOCK-29 | Windows without D10 | Start app | Exit `WINDOWS_MODE_BLOCKED` | Starts | `fs/windows-d10.txt` |

## GC/reference tests

| ID | Preconditions | Execution steps | Expected result | Failure condition | Evidence |
|---|---|---|---|---|---|
| T-GC-07 | Snapshot LIVE; one reference | Insert reference; run GC | GC denied; state remains LIVE | DELETE_INTENT | `gc/ref-before.txt` |
| T-GC-08 | Snapshot DELETE_INTENT | Insert reference | `SNAPSHOT_NOT_REFERENCEABLE` | Reference inserted | `gc/ref-after.txt` |
| T-GC-09 | GC recheck paused; concurrent reference | Start reference insert and GC | One serialized winner; no referenced delete | Both succeed | `gc/race-recheck.txt` |
| T-GC-10 | GC just before rename; reference insert | Insert reference | Reference rejected; no delete | Delete proceeds | `gc/race-quarantine.txt` |
| T-GC-11 | Two GC workers | Start both on same LIVE snapshot | One DELETE_INTENT; one no-op | Two intents/delete | `gc/two-workers.txt` |
| T-GC-12 | Crash after DELETE_INTENT | Kill; recover | Preserve/quarantine safely; no unsafe delete | File lost | `gc/crash-intent.txt` |
| T-GC-13 | Crash after rename before QUARANTINED | Kill; recover | Matrix resolves; no delete | Ambiguous file deleted | `gc/crash-rename.txt` |
| T-GC-14 | Snapshot QUARANTINED | Insert reference | Rejected | Inserted | `gc/ref-quarantined.txt` |
| T-GC-15 | Snapshot DELETE_INTENT | Insert snapshot_refs | Rejected | Inserted | `gc/ref-fk.txt` |
| T-GC-16 | Snapshot QUARANTINED | Insert snapshot_refs | Rejected | Inserted | `gc/ref-fk-q.txt` |
| T-GC-17 | Snapshot LIVE | Insert reference then GC | GC denied | DELETE_INTENT | `gc/ref-live.txt` |
| T-GC-18 | `manual_hold` reference | Run GC | GC denied until hold removed | DELETE_INTENT | `gc/manual-hold.txt` |

## SQLite/writer tests

| ID | Preconditions | Execution steps | Expected result | Failure condition | Evidence |
|---|---|---|---|---|---|
| T-SQL-03 | Deferred transaction attempted outside helper | Run static check | Static check fails the build | Deferred write accepted | `sql/deferred.txt` |
| T-SQL-04 | Writer writes before `write_mode` read | Run protected write path | `WRITE_BLOCKED` | Write commits | `sql/order.txt` |
| T-SQL-05 | `fn` raises after a write | Call `protected_write` | Rollback; no partial row | Partial row | `sql/rollback.txt` |
| T-SQL-06 | All T1/T2/T5/T6 call sites | AST scan | Zero raw transactions outside `data/db_write.py` | Raw transaction found | `sql/ast.txt` |

## Policy/cache tests

| ID | Preconditions | Execution steps | Expected result | Failure condition | Evidence |
|---|---|---|---|---|---|
| T-POL-05 | D3 undecided | Fetch ticker with cache enabled | No `.cache` write | File written | `policy/d3.txt` |
| T-POL-06 | D9 undecided; sensitive mode | Start app | `POLICY_BLOCKED` | Starts | `policy/d9.txt` |
| T-POL-07 | Existing `.cache` raw files | Start app | Quarantine/report; no trust | Raw cache read | `policy/existing.txt` |
| T-POL-08 | Approved provider/cache | Fetch ticker | Atomic write; policy decision recorded | Partial/temp leak | `policy/approved.txt` |
| T-POL-09 | Backup/export attempted | Run backup/export | Independent policy check; block if undecided | Unapproved export | `policy/export.txt` |

## Schema/backup tests

| ID | Preconditions | Execution steps | Expected result | Failure condition | Evidence |
|---|---|---|---|---|---|
| T-FK-02 | Missing snapshot | Insert snapshot_refs | FK violation | Orphan row | `schema/fk.txt` |
| T-BAK-09 | Existing marker; restart | Replay same generation with changed content | `RECOVERY_REQUIRED`; no completion | Accepted as COMPLETED | `backup/replay.txt` |
| T-BAK-10 | Backup marker written, DB not COMPLETED | Restart | `RECOVERY_REQUIRED` | Reports complete | `backup/marker-db.txt` |
| T-BAK-11 | DB COMPLETED, marker absent | Restart | `RECOVERY_REQUIRED` | Reports complete | `backup/db-marker.txt` |

## Test status

| Status | Count |
|---|---:|
| SPECIFIED | 36 |
| IMPLEMENTED | 0 |
| EXECUTED | 0 |
| PASSED | 0 |
| FAILED | 0 |

No test may be marked PASSED until it has executed and produced the evidence file.
