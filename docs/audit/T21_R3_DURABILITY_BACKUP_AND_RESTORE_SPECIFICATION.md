# T21 REVISION 3 — DURABILITY, BACKUP AND RESTORE SPECIFICATION

Revision: **R3**
Supersedes: R2 durability/backup
Role B findings addressed: P1-2, P1-11, P2-5
Authoritative subsystem: SQLite durability; selected backup protocol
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
assumption. Local filesystem only; network mounts unsupported. Busy timeout:
max 3 jittered retries then `STORAGE_BUSY`. Startup/periodic `integrity_check` +
`foreign_key_check`; failure blocks writes. ENOSPC/I/O: abort transaction,
`FAILED_STORAGE`, stop writes, no durable result. WAL checkpoint passive; truncate
after backup; failure stops writes.

## 2. Selected backup protocol: QUIESCED BACKUP GENERATION

This is the only supported active-write protocol. The online-backup alternative is
not authorized for the current implementation.

1. Acquire backup generation lock (same process lock plus `backup_mode` flag).
2. Set `backup_mode=ON`; reject/queue new T1/T2/T5/T6 writes; allow reads.
3. Wait for all active write transactions to finish; confirm no writer.
4. Record `generation_id`, schema version, high-water run/audit sequence.
5. Use SQLite **Online Backup API** to create DB snapshot; run `integrity_check`.
6. Freeze snapshot publication: enumerate `snapshot_refs` for runs up to high-water;
   copy referenced snapshots/manifests; compute hashes.
7. Write `backup_generations` + `backup_snapshot_members` in one transaction.
8. Write completion marker + generation hash; `fsync`; clear `backup_mode`.
9. On crash, generation remains incomplete; delete/quarantine only after audit;
   no incomplete generation is valid.

Backup membership: every backup-required snapshot has a
`backup_snapshot_members` row. A backup is valid only if DB high-water, membership,
snapshot hashes, and manifest hash reconcile.

## 3. Restore

Restore DB, run integrity/FK checks, restore snapshots/manifests, verify every
membership hash, compare high-water mark. Missing/corrupt membership fails restore;
no silent `COMPLETED` run. A lower high-water mark requires explicit reconciliation.

## 4. Storage/outbox exhaustion

Monitor DB/WAL/snapshot free space and outbox pending; alert 80%, stop new jobs at
95%; reserve headroom; never delete audit/run/referenced snapshots. Outbox >10,000:
stop enqueue, alert, retain rows; permanent failure dead-letter with audit. Resume
only after integrity/FK/space checks.

## 5. Limits

No zero-loss claim. D4/D5 RPO/RTO remain UNDECIDED. No backup evidence exists.

**T21 R3 DURABILITY, BACKUP AND RESTORE SPECIFICATION COMPLETE.**
