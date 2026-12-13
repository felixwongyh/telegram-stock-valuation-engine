# T21 REVISION 4 — TARGET ARCHITECTURE DESIGN

Revision: **R4**
Supersedes: R3 target design
Role B findings addressed: P0-1, P1-1–P1-4, P2-1–P2-3
Authoritative subsystem: integrated target and process ownership
Implementation authorization: **NONE**

## 1. Architecture

Single-process service + SQLite WAL + immutable snapshot archive + DB jobs/outbox.
One kernel-owned lock per database directory. No external CAS/anchor/identity
ledger/KMS.

## 2. Process ownership protocol (P0-1)

### Linux (supported)

Authoritative lock: **abstract Unix-domain socket** in the kernel namespace.

1. Resolve DB directory with `realpath()`; open directory fd; read `st_dev`/`st_ino`.
2. Lock name: `\0UVE_<sha256(st_dev:st_ino)>` (abstract namespace, no filesystem
   pathname, no `sem_unlink`).
3. `socket(AF_UNIX, SOCK_STREAM|SOCK_CLOEXEC)`; `bind()` to the abstract name.
4. `bind()` success = ownership. `EADDRINUSE` = another process owns it; exit
   `SINGLE_INSTANCE_LOCK_HELD` before DB open.
5. Keep socket fd open for process lifetime; close on clean exit.
6. Crash/kill closes the fd and releases the abstract name automatically.
7. No stale lock object, no unlink, no pathname replacement. Metadata file is
   diagnostic only and not ownership.
8. Path aliases/symlinks resolve to the same directory inode; hard links to a
   directory are not valid; relative/absolute paths canonicalized. Case sensitivity
   follows the filesystem.
9. Different DB directories produce different inode-derived names. Collision
   resistance is SHA-256; a collision is treated as fatal.
10. CLI and bot use the same DB-directory resolution and bind path before DB open.

### Windows (supported after test)

Authoritative lock: **named mutex** `Global\UVE_<sha256(volume_serial:file_id)>`.

1. Open DB directory handle; get volume serial + file ID.
2. `CreateMutexW` with a security descriptor whose DACL grants only the service
   account SID and Administrators; `Global\` namespace requires the service
   privilege; if unavailable, startup fails (no fallback).
3. `WaitForSingleObject(0)`: `WAIT_OBJECT_0` = ownership; `WAIT_ABANDONED` =
   previous owner crashed; recover by taking ownership and verifying DB integrity;
   `WAIT_TIMEOUT` = exit `SINGLE_INSTANCE_LOCK_HELD`.
4. Keep handle open; close on clean exit. Crash releases/abandons the mutex.
5. Global namespace coordinates services and interactive sessions; ACL prevents
   unrelated users from creating/opening a parallel object.
6. Path aliases resolved to the same directory file ID; symlinks resolved; volume
   serial + file ID identifies the directory.

### Unsupported

macOS/POSIX without Linux abstract sockets, network-mounted DB, multi-container
shared volumes. No pathname lock fallback is permitted. If the platform cannot
provide the named kernel object/ACL, startup fails.

### Recovery

Linux: kill/unblock the owning process; kernel releases. Windows: if abandoned,
take ownership after integrity check; if ACL/permission failure, operator fixes
ACL and restarts. No automatic deletion of any lock artifact.

## 3. Integrated lifecycle

1 request → 2 identity → 3 D6 policy → 4 job → 5 claim → 6 provider attempt →
7 observation → 8 input manifest → 9 snapshot publish → 10 normalize → 11 validate
→ 12 routing → 13 qualification → 14 valuation → 15 persist → 16 audit → 17 job
completion → 18 outbox → 19 delivery → 20 ack → 21 retention → 22 GC → 23 restore
→ 24 replay. T5 commits qualification/results/audit/job/outbox atomically.

## 4. Authoritative documents

Schema/FKs: `T21_R4_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md`; backup:
`T21_R4_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md`; snapshot/GC:
`T21_R4_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md`; jobs/outbox:
`T21_R4_JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION.md`; repro/audit:
`T21_R4_REPRODUCIBILITY_AND_AUDIT_SPECIFICATION.md`; security:
`T21_R4_SECURITY_RETENTION_AND_ENCRYPTION_SPECIFICATION.md`.

## 5. Limits

No runtime evidence. D1–D6/D9 gate implementation; D3/D9 gate raw/sensitive storage.

**T21 R4 TARGET ARCHITECTURE DESIGN COMPLETE.**
