# T21 REVISION 5 — DURABILITY, BACKUP AND RESTORE SPECIFICATION

Revision: **R5**
Supersedes: R4 durability/backup
Role B findings addressed: P1-6, P1-7, P2-5
Authoritative subsystem: SQLite durability, writer admission, backup state
Implementation authorization: **NONE**

## SQLite contract

```sql
PRAGMA journal_mode=WAL;
PRAGMA synchronous=FULL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=5000;
PRAGMA wal_autocheckpoint=1000;
PRAGMA journal_size_limit=67108864;
PRAGMA temp_store=MEMORY;
```

Local FS only; network mounts rejected. Busy timeout: 3 jittered retries then `STORAGE_BUSY`. Startup/periodic integrity/FK checks; failure blocks writes. ENOSPC/I/O → `FAILED_STORAGE`; no durable result. WAL checkpoint passive; truncate after backup.

## Writer admission (exact)

Every protected write (T1/T2/T5/T6) executes:

```sql
BEGIN IMMEDIATE;
SELECT write_mode FROM system_state WHERE id=1;
-- if write_mode != 'OPEN': ROLLBACK; return WRITE_BLOCKED
-- perform protected mutations
COMMIT;
```

Because `BEGIN IMMEDIATE` acquires SQLite's write lock before reading `write_mode`, a writer admitted before QUIESCING must finish before backup can commit QUIESCING; a writer after QUIESCING sees `QUIESCING` and fails. No separate active-writer table is required.

## Backup state machine

`REQUESTED → QUIESCING → QUIESCED → DB_BACKUP_CREATED → MEMBERSHIP_FROZEN → SNAPSHOTS_COPIED → MANIFEST_VERIFIED → COMPLETED`; `FAILED`, `RECOVERY_REQUIRED`, `EXPIRED`.

T-B0:

```sql
BEGIN IMMEDIATE;
INSERT backup_generations(state='REQUESTED',...);
UPDATE system_state SET write_mode='QUIESCING', backup_generation_id=:g;
COMMIT;
```

T-B1: `BEGIN IMMEDIATE; UPDATE backup_generations SET state='QUIESCED'; UPDATE system_state SET write_mode='QUIESCED'; COMMIT;` — no writer holds the write lock at this point.

T-B2: SQLite Online Backup API → `DB_BACKUP_CREATED`.
T-B3: enumerate snapshots; insert membership; commit → `MEMBERSHIP_FROZEN`.
T-B4: copy/pin snapshots; verify hashes → `SNAPSHOTS_COPIED`.
T-B5: canonical manifest → `MANIFEST_VERIFIED`.
T-B6: marker → `COMPLETED` + `write_mode=OPEN`.

Crash recovery: `write_mode != OPEN` on startup → no writes; recovery table decides resume/abort. A restart never resumes writes merely because the process restarted.

## GC/backup barrier

GC admission is `BEGIN IMMEDIATE`; if `write_mode != OPEN`, deny. Therefore GC cannot select a snapshot during `QUIESCING`/`QUIESCED`/backup. After `MEMBERSHIP_FROZEN`, GC may run but checks `backup_snapshot_members` and non-expired generations. No snapshot required by an active/recoverable/retained backup can enter DELETE_INTENT.

## Completion marker

Canonical JSON sorted keys UTF-8: `generation_id`, `db_hash`, `snapshot_manifest_hash`, `high_water_sequence`, `membership_hash`, `created_at`. Temp `.<generation>.marker.tmp.<pid>` with `O_EXCL`; write/fsync; rename; fsync parent. DB `COMPLETED` must match marker SHA-256. Marker without DB completion = incomplete; DB completion without marker = `RECOVERY_REQUIRED`; marker generation mismatch = `RECOVERY_REQUIRED`.

## Restore

Restore DB/integrity/FK, snapshots/manifests, verify membership/hash, compare high-water. Missing/corrupt membership fails restore; no silent COMPLETED. Lower high-water requires explicit reconciliation.

**T21 R5 DURABILITY, BACKUP AND RESTORE SPECIFICATION COMPLETE.**
