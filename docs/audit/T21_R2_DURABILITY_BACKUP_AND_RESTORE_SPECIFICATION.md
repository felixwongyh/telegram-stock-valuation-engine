# T21 REVISION 2 — DURABILITY, BACKUP AND RESTORE SPECIFICATION

Revision: **R2**
Supersedes: R1 durability/backup sections
Role B findings addressed: P1-2, P1-6, P1-11, P2-5
Authoritative subsystem: SQLite durability and backup/restore
Implementation authorization: **NONE**

## 1. SQLite operational contract

Every connection:

```sql
PRAGMA journal_mode=WAL;
PRAGMA synchronous=FULL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=5000;
PRAGMA wal_autocheckpoint=1000;
PRAGMA journal_size_limit=67108864;
PRAGMA temp_store=MEMORY;
```

- `FULL` syncs WAL/database at commit; it does not protect against filesystem,
  controller, or hardware lying about durability.
- Local filesystem only; network mounts unsupported.
- `busy_timeout` expiry: bounded retry (max 3, jittered), then `STORAGE_BUSY`.
- WAL checkpoint: passive at startup/idle; `wal_checkpoint(TRUNCATE)` after backup
  or when WAL exceeds threshold. Checkpoint failure stops writes.
- Startup: `integrity_check`, `foreign_key_check`, schema version, orphan checks.
  Failure is fail-closed; no worker starts.
- Disk full/ENOSPC/I/O error: abort transaction; mark job `FAILED_STORAGE`; stop
  writes; do not report durable result; retain WAL/DB for recovery.
- Power loss: recovery via SQLite WAL; if integrity fails, restore backup.

## 2. Transaction boundaries

T1 request/job create; T2 claim; T3 observation + snapshot/manifest registration;
T4 run/input binding; T5 qualification+results+audit+job complete+outbox; T6
delivery ack; T7 retry/terminal job update. No network/model work inside a DB
transaction.

## 3. Backup generation protocol

1. Acquire backup generation lock (exclusive with writes; or use SQLite online
   backup API and a snapshot freeze).
2. Record `generation_id`, DB schema version, high-water run/audit sequence.
3. Back up DB using SQLite backup API/`VACUUM INTO`; verify `integrity_check`.
4. Snapshot tree/manifest must be frozen at the same generation; capture file list
   + hashes; include only snapshots referenced by runs up to high-water mark.
5. Write `backup_generations` row with DB hash + snapshot manifest hash.
6. Write completion marker atomically; incomplete generation is invalid.

A backup is valid only when:
- DB references and snapshot files reconcile against the same generation;
- all referenced snapshot hashes verify;
- high-water mark and audit sequence match the backup catalog.

## 4. Restore

1. Restore DB to new instance; run integrity/foreign-key checks.
2. Restore snapshot tree/manifests; verify every referenced hash.
3. Compare backup high-water mark with current history; a lower mark requires
   explicit reconciliation and must not silently delete later runs.
4. If any referenced snapshot is missing/corrupt, restore fails for that run; no
   `COMPLETED` status.

## 5. Storage exhaustion and outbox backlog

- Monitor DB/WAL/snapshot free space and outbox pending count; alert at 80% of
  configured quota and stop accepting new jobs at 95%.
- Reserve operational headroom for WAL checkpoint, backup, and recovery; never
  delete audit events, completed runs, or referenced snapshots to free space.
- Snapshot quota is per-generation; GC only under the snapshot lifecycle rules.
- Outbox backlog >10,000: stop enqueueing new deliveries, alert operator, retain
  existing outbox rows; delivery retry continues with backoff.
- Permanent delivery failure moves to `FAILED`/dead-letter state with audit; no
  silent deletion.
- After capacity returns, resume only after integrity/FK/space checks.

## 6. Limits

No zero-loss claim. RPO/RTO remain D4/D5 owner decisions. No backup evidence exists
until implementation.

**T21 R2 DURABILITY, BACKUP AND RESTORE SPECIFICATION COMPLETE.**
