# T21 REVISION 5 — TARGET ARCHITECTURE DESIGN

Revision: **R5**
Supersedes: R4 target design
Role B findings addressed: P0-1, P1-5, P1-6, P1-7, P1-9
Authoritative subsystem: integrated target, lock, lifecycle
Implementation authorization: **NONE**

## 1. Architecture

Single-process service + SQLite WAL + immutable snapshot archive + DB jobs/outbox. One stable local lock-file inode per database; no network/multi-host deployment. No external CAS/anchor/identity ledger/KMS.

## 2. Supported deployment contract

| Environment | Supported? | Detection | Enforcement | Failure |
|---|---|---|---|---|
| Linux local FS, one host, one/many containers sharing same local inode | Yes | lock-file `st_dev:st_ino`, `statfs` allowlist | `flock` on same inode | exit |
| Linux different network namespaces, same local FS | Yes | same inode; netns irrelevant to flock | `flock` | exit |
| Linux different mount namespaces, same underlying inode | Yes | same `st_dev:st_ino` | `flock` | exit |
| Two hosts/network FS (NFS/SMB/FUSE) | No | `statfs` type + config deny | reject | exit |
| Unprovisioned lock file/dir | No | open/fstat failure | reject | exit |
| Windows without approved D10 | No | D10 UNDECIDED | block | exit |

## 3. Lock protocol (P0-1)

Lock resource: a **pre-provisioned lock file** at `<lock_dir>/<sha256(canonical_db_dir_st_dev:st_ino)>.lock`, owned by a lock-owner account, mode `0444`; parent `lock_dir` mode `0755` owned by root/lock-owner, **not writable by the application account**. The application opens it read-only; it cannot create, unlink, rename, or replace it.

Acquisition order:

1. `open(db_dir, O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW)`.
2. `fstat(db_dir_fd)` → `db_dev:db_ino`; reject symlink/non-directory.
3. Derive lock name from `db_dev:db_ino`; `openat(lock_dir_fd, name, O_RDONLY|O_CLOEXEC|O_NOFOLLOW)`.
4. `fstat(lock_fd)`; require regular file, `st_nlink==1`, `st_dev/st_ino` equal to `fstatat(lock_dir_fd,name,AT_SYMLINK_NOFOLLOW)`.
5. `flock(lock_fd, LOCK_EX|LOCK_NB)`; `EWOULDBLOCK` → exit `SINGLE_INSTANCE_LOCK_HELD`.
6. Re-verify `fstatat` inode matches `lock_fd` after lock; mismatch → unlock/exit.
7. Keep both fds open for process lifetime; release on clean exit.

Properties:

- `flock` is inode-based; different net/mount namespaces sharing the same local inode contend.
- `O_NOFOLLOW` + `fstat` prevent symlink substitution; `nlink==1` prevents link-count aliasing.
- Lock dir not writable by app prevents unlink/recreate; a privileged admin can still replace it, outside threat model.
- `realpath` is not used for identity; fd identity is authoritative; pathname only locates the provisioned lock.
- Fork: `O_CLOEXEC` plus `os.register_at_fork(after_in_child=close_lock_fds)`; subprocesses use `close_fds=True`; no child retains the lock.
- Crash: kernel releases flock; lock file remains; next process locks it. No stale lock file.
- DoS: a process holding the lock blocks others; fail closed; operator identifies/kills holder.
- Every entry point (`bot`, `demo`, `demo_fast`, scripts) calls `acquire_lock()` before `sqlite3.connect`; no fallback path.
- Unsupported FS/lock file missing/permission failure → exit before DB open.

Windows (D10): named mutex `Global\UVE_<hash>` with configurable SDDL granting service SID + Administrators; `CreateMutexW`/`WaitForSingleObject(0)`; `WAIT_ABANDONED` → integrity check then proceed; timeout/ACL failure → exit. Exact service SID is D10; until approved Windows mode is blocked. No fallback.

## 4. Lifecycle

`REQUEST → POLICY_RESOLUTION → POLICY_DECISION → PROVIDER_FETCH → TRANSIENT_PROCESSING → APPROVED_PERSISTENCE → QUALIFICATION → VALUATION → T5 PERSIST → OUTBOX → DELIVERY`.

`POLICY_BLOCKED` prevents raw persistence/cache/snapshot/backup/export. Provider fetch may occur only transiently if policy permits; otherwise blocked before fetch. T5 commits qualification/results/audit/job/outbox atomically.

## 5. Authoritative docs

Schema: `T21_R5_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md`; backup: `T21_R5_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md`; snapshot/GC: `T21_R5_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md`; jobs/outbox: `T21_R5_JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION.md`; repro/audit: `T21_R5_REPRODUCIBILITY_AND_AUDIT_SPECIFICATION.md`; security: `T21_R5_SECURITY_RETENTION_AND_ENCRYPTION_SPECIFICATION.md`.

**T21 R5 TARGET ARCHITECTURE DESIGN COMPLETE.**
