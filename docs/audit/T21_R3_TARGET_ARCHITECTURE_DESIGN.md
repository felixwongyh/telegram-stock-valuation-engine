# T21 REVISION 3 — TARGET ARCHITECTURE DESIGN

Revision: **R3**
Supersedes: R2 target design
Role B findings addressed: P1-1–P1-16; P2-1–P2-9
Authoritative subsystem: integrated target and process ownership
Implementation authorization: **NONE**

## 1. Architecture

Single-process service + SQLite WAL + immutable snapshot archive + DB jobs/outbox.
One OS-native named lock owns the DB. No external CAS/anchor/identity ledger/KMS.

## 2. Process ownership protocol (P1-1)

Authoritative mechanism: **OS-native named lock**, not a pathname lock file.

| Platform | Mechanism | Status |
|---|---|---|
| Linux/macOS POSIX | POSIX named semaphore (`sem_open` + `sem_trywait`), name = `/UVE_<sha256(canonical_db_path)[:32]>` | Supported |
| Windows | named mutex (`CreateMutexW`, name `Global\\UVE_<sha256>`) | Supported after test |
| Network-mounted FS | named kernel lock may not coordinate across hosts | Unsupported |
| Multi-container shared volume | named lock namespace not shared reliably | Unsupported |

Protocol:

1. Canonicalize DB path; derive lock name.
2. POSIX: `sem_open(name, O_CREAT, 0600, 1)` then `sem_trywait`; Windows:
   `CreateMutexW` then `WaitForSingleObject(0)`.
3. Failure → exit `SINGLE_INSTANCE_LOCK_HELD`; no DB open.
4. Write diagnostic metadata file (PID, process start time, host/boot ID, DB path,
   lock version) only for operators; metadata is not ownership.
5. Hold until clean shutdown; release semaphore/mutex; close handles.
6. Crash: kernel object may persist (POSIX semaphore) or be abandoned (Windows
   mutex). Startup fails closed; operator verifies no process, then removes/recreates
   the named object. No automatic stale deletion.
7. PID reuse is irrelevant: ownership is the named kernel object, not PID.
8. CLI and bot use the same canonical DB path/name; both acquire before DB open.
9. Any pathname substitution of a metadata file cannot create a second lock
   resource; the named object is independent of file paths.
10. Permission failure/unsupported platform → exit; no fallback lock.

A pathname lock file is not authoritative. If implementation cannot provide the
named object on a platform, that platform is unsupported.

## 3. Integrated lifecycle

1 request → 2 request identity → 3 D6 policy → 4 job create → 5 claim → 6 provider
attempt → 7 immutable observation → 8 input manifest → 9 snapshot publish →
10 normalize → 11 validate → 12 routing evidence → 13 qualification → 14 valuation
→ 15 persist results/assumptions → 16 audit event → 17 job completion → 18 outbox
→ 19 delivery → 20 ack/unknown → 21 retention → 22 GC → 23 restore → 24 replay.

T5 atomically commits qualification/results/audit/job/outbox. No network/model work
inside a DB transaction. A stage never implies a later stage succeeded.

## 4. Authoritative documents

Schema/FKs: `T21_R3_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md`; backup:
`T21_R3_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md`; snapshot/GC:
`T21_R3_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md`; jobs/outbox:
`T21_R3_JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION.md`; repro/audit:
`T21_R3_REPRODUCIBILITY_AND_AUDIT_SPECIFICATION.md`; security:
`T21_R3_SECURITY_RETENTION_AND_ENCRYPTION_SPECIFICATION.md`.

## 5. Limits

No runtime evidence. D1–D6 and D9 gate implementation.

**T21 R3 TARGET ARCHITECTURE DESIGN COMPLETE.**
