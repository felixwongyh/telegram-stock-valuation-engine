# T21 REVISION 4 — DURABILITY, BACKUP AND RESTORE SPECIFICATION

Revision: **R4**
Supersedes: R3 durability/backup
Role B findings addressed: P1-1, P1-2, P2-3
Authoritative subsystem: SQLite durability; durable backup state machine
Implementation authorization: **NONE**

## 1. SQLite contract

```sql
PRAGMA journal_mode=WAL;
PRAGMA synchronous=FULL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=5000;
PRAGMA wal_autocheckpoint=1000;
PRAGMA journal_size_limit=67108864;
PRAGMA temp_store=MEMORY;
```

`FULL` syncs WAL/database at commit; filesystem/controller durability remains an
assumption. Local filesystem only; network mounts unsupported. Busy timeout: max
3 jittered retries then `STORAGE_BUSY`. Startup/periodic `integrity_check` +
`foreign_key_check`; failure blocks writes. ENOSPC/I/O: abort transaction,
`FAILED_STORAGE`, stop writes. WAL checkpoint passive; truncate after backup;
failure stops writes.

## 2. Durable backup state machine

This is the only supported active-write protocol.

| State | Durable action | Write admission |
|---|---|---|
| REQUESTED | insert `backup_generations` + `system_state.write_mode=QUIESCING` in T-B0 | new writes rejected |
| QUIESCING | wait for active write transactions | rejected |
| QUIESCED | update state after no writers | rejected |
| DB_BACKUP_CREATED | SQLite Online Backup API + integrity check | rejected |
| MEMBERSHIP_FROZEN | enumerate snapshots; insert `backup_snapshot_members`; commit | rejected |
| SNAPSHOTS_COPIED | copy/pin snapshot bytes; hash | rejected |
| MANIFEST_VERIFIED | canonical manifest + hash | rejected |
| COMPLETED | marker + DB completion | open after commit |
| FAILED | failure reason; membership retained | recovery required |
| RECOVERY_REQUIRED | crash/reconciliation | rejected until resolved |
| EXPIRED | retention expiry; membership released | normal |

T-B0 inserts `REQUESTED` and sets `write_mode=QUIESCING` atomically. A restart sees
`write_mode` and does not resume writes; it runs recovery. Writes resume only after
`COMPLETED` or explicit safe abort.

## 3. Ordering

1. T-B0: `REQUESTED` + `write_mode=QUIESCING`.
2. Wait active writers; `QUIESCED`.
3. SQLite Online Backup API; `DB_BACKUP_CREATED`; integrity check.
4. Enumerate required snapshots; insert membership; commit; `MEMBERSHIP_FROZEN`.
5. Copy/pin snapshot bytes; verify hashes; `SNAPSHOTS_COPIED`.
6. Canonical manifest; `MANIFEST_VERIFIED`.
7. Write completion marker temp → fsync → atomic rename → fsync dir.
8. DB transaction: `COMPLETED` + `write_mode=OPEN` + marker hash.
9. If crash before 8: marker/DB mismatch → `RECOVERY_REQUIRED`; no valid backup.

Membership is committed **before** copying, so GC cannot delete a required snapshot
between enumeration and protection.

## 4. Completion marker

Canonical JSON: generation_id, db_hash, snapshot_manifest_hash, high_water_sequence,
membership_hash, created_at. Write temp, fsync, rename, fsync parent. DB completion
must match marker hash. Marker without DB completion is incomplete; DB completion
without marker is `RECOVERY_REQUIRED`.

## 5. GC/backup coordination

Backup holds `system_state.write_mode` and DB write lock for T-B0/T-B3/T-B7. GC
checks `backup_snapshot_members` and backup state; a snapshot in a non-expired
generation cannot be deleted. Membership release only after `EXPIRED` transaction.

## 6. Restore

Restore DB, integrity/FK, snapshots/manifests, verify every membership hash,
compare high-water. Missing/corrupt membership fails restore; no silent COMPLETED.
Lower high-water requires explicit reconciliation.

## 7. Limits

No zero-loss claim; D4/D5 remain UNDECIDED. No runtime evidence.

**T21 R4 DURABILITY, BACKUP AND RESTORE SPECIFICATION COMPLETE.**
