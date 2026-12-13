# T21 R6 — P0 REMEDIATION SPECIFICATION

Status: **DESIGN COMPLETE — NOT IMPLEMENTED**
Findings: N-01 canonical lock directory; N-02 snapshot GC race
Implementation authorization: **NONE**

## N-01 — Canonical lock directory

### Root cause

R5 used `<lock_dir>/<sha256(db_dir_dev:db_ino)>.lock` but never defined
`lock_dir`. Two processes could use different lock directories for the same DB,
open different files, and both acquire `LOCK_EX`.

### Resolution

**One fixed, non-configurable state root per operating-system user.**

POSIX:
- `XDG_STATE_HOME` if set, else `~/.local/state`; append `uve`.
- `state_root = <state>/uve`.
- `lock_dir = state_root/locks`.
- No environment variable, CLI flag, config file, or API parameter may override
  `lock_dir`.

Canonical DB identity:
- `db_path = Path(input).expanduser().resolve(strict=False)`.
- `db_parent = db_path.parent.resolve(strict=True)`.
- `db_id = sha256(f"{db_parent.stat().st_dev}:{db_parent.stat().st_ino}:{db_path.name}")`.
- Lock file = `lock_dir/{db_id}.lock`.

Using the parent directory inode plus basename keeps the identity stable whether
the DB file exists yet or not. Symlinked DB paths resolve to the same target and
therefore the same lock. Hard-link aliases and renamed DB directories are outside
the personal-use contract and must be documented as unsupported.

### Directory/file provisioning

1. Create `lock_dir` with `os.makedirs(lock_dir, mode=0o700, exist_ok=True)`.
2. `os.open(lock_dir, O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW)`.
3. `fstat`: require directory, owner `st_uid == os.geteuid()`, mode has no
   group/other permission bits (`mode & 0o077 == 0`).
4. Open lock file with
   `O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW`, mode `0600`.
5. `fstat`: require regular file, `st_nlink == 1`, owner == euid.
6. `flock(fd, LOCK_EX|LOCK_NB)`; `EWOULDBLOCK`/`EAGAIN` → exit
   `SINGLE_INSTANCE_LOCK_HELD`.
7. Re-`fstat`; if inode/dev changed, unlock and fail.
8. Keep the lock fd and lock-dir fd open for process lifetime.

This intentionally drops R5’s separate lock-owner account and 0444 read-only file.
A personal single-user application runs as the owner; a separate account is not
available. The threat model excludes a malicious same-user process. The fixed
state root, no caller override, `O_NOFOLLOW`, owner/mode checks, and `flock`
provide accidental-concurrency protection without enterprise provisioning.

### Why two processes cannot get different lock files

- `lock_dir` is a constant derived from the OS user, not caller input.
- `db_id` is derived from the resolved DB path, not caller input.
- Every entry point (`bot`, `demo`, `demo_fast`, scripts) must call
  `acquire_instance_lock(db_path)` before `sqlite3.connect`.
- No API accepts a `lock_dir` argument. `UVE_LOCK_DIR` is not read.
- A second process with the same DB path computes the same `lock_dir` and
  `db_id`, opens the same inode, and fails `LOCK_EX`.

### Unsupported

- Two OS users sharing one DB.
- Containers/network namespaces with different state roots.
- Network filesystems.
- DB directory rename/replacement while a process holds the lock.
- Hard-link aliases of the DB.

These must be documented and rejected where detectable.

### Acceptance

- T-LOCK-20: two processes, same DB, different working directories, one lock.
- T-LOCK-21: symlink/relative DB path resolves to same lock.
- T-LOCK-22: `UVE_LOCK_DIR`/config override is ignored.
- T-LOCK-23: lock dir owner/mode violation fails closed.
- T-LOCK-24: second process exits `SINGLE_INSTANCE_LOCK_HELD`.
- T-LOCK-25: crash/restart releases lock; no stale state.

## N-02 — Snapshot GC race

### Root cause

R5 committed the reference recheck, then renamed to quarantine. A new reference
could be inserted after the recheck commit and before the rename.

### Selected protocol: B — reject references to non-LIVE snapshots

Use one serialized write boundary for reference insertion and GC intent.

**Reference insertion:**

```sql
BEGIN IMMEDIATE;
SELECT state FROM snapshot_deletions WHERE snapshot_id=:id;
-- if state != 'LIVE': ROLLBACK; raise SNAPSHOT_NOT_REFERENCEABLE
INSERT INTO snapshot_refs(snapshot_id, run_id, ref_kind, created_at)
VALUES (:id, :run, :kind, :now);
COMMIT;
```

If no `snapshot_deletions` row exists, treat as `LIVE` and insert a `LIVE` row in
the same transaction before inserting the reference.

**GC intent:**

```sql
BEGIN IMMEDIATE;
SELECT 1 FROM snapshot_refs WHERE snapshot_id=:id LIMIT 1;
-- if a reference exists: ROLLBACK; no deletion
UPDATE snapshot_deletions
   SET state='DELETE_INTENT', intent_at=:now
 WHERE snapshot_id=:id AND state='LIVE';
-- if rowcount != 1: ROLLBACK; no deletion
COMMIT;
```

After `DELETE_INTENT` commits, any reference insertion sees non-LIVE and is
rejected. No reference can appear after intent. This is simpler and safer than
holding a DB write lock across filesystem rename.

**Quarantine and recovery:**

1. `DELETE_INTENT` committed.
2. Rename original → `quarantine/<id>`; fsync parent.
3. `BEGIN IMMEDIATE; UPDATE state='QUARANTINED' WHERE state='DELETE_INTENT'; COMMIT`.
4. Unlink files; fsync parent.
5. `UNLINKED`, then `DELETED`.
6. Any mismatch → `RECOVERY_REQUIRED`; preserve files.

**Concurrent GC:** `UPDATE ... WHERE state='LIVE'` is a compare-and-swap; only one
worker wins. Losers no-op.

**Existing reference:** any reference present before intent blocks deletion.

**Interrupted recovery:** if `DELETE_INTENT` and a reference exists (should not
happen), preserve and move `RECOVERY_REQUIRED`; never delete. If `QUARANTINED` and a
reference exists, preserve and move `RECOVERY_REQUIRED`; never restore automatically
without manual reconciliation.

### Required tests

- T-GC-07: reference before DELETE_INTENT → deletion denied.
- T-GC-08: reference after DELETE_INTENT → `SNAPSHOT_NOT_REFERENCEABLE`.
- T-GC-09: reference during GC recheck → one serialized winner; no deletion.
- T-GC-10: reference immediately before quarantine → rejected.
- T-GC-11: two concurrent GC workers → one DELETE_INTENT, one no-op.
- T-GC-12: crash after DELETE_INTENT → recovery preserves or quarantines safely.
- T-GC-13: crash after rename before QUARANTINED → matrix resolves; no delete.
- T-GC-14: reference to QUARANTINED snapshot → rejected.

### Acceptance

No snapshot with a valid reference may enter quarantine. A snapshot in
`DELETE_INTENT` or `QUARANTINED` may not receive a new reference. All recovery
paths preserve ambiguous files as `RECOVERY_REQUIRED`.

## P0 closure statement

N-01 and N-02 are closed at the design level. They are not implemented and not
tested. Implementation remains blocked by owner decisions D1–D6 and D3/D9/D10.
