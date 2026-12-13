# T21 REVISION 2 — TARGET ARCHITECTURE DESIGN

Revision: **R2**
Supersedes: T21 original/R1 target design
Role B findings addressed: P1-1–P1-14; P2-1–P2-7
Authoritative subsystem: integrated target lifecycle
Implementation authorization: **NONE**

## 1. Architecture

Single-process service + SQLite WAL + immutable snapshot archive + DB-backed jobs +
Telegram outbox. One OS lock owns the DB. External CAS/anchor/identity-ledger/KMS/
HSM are not used.

## 2. Authoritative subsystem map

| Concern | Authoritative R2 document |
|---|---|
| Schema/FKs | `T21_R2_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md` |
| Durability/backup | `T21_R2_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md` |
| Snapshot/GC | `T21_R2_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md` |
| Jobs/outbox | `T21_R2_JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION.md` |
| Reproducibility/audit | `T21_R2_REPRODUCIBILITY_AND_AUDIT_SPECIFICATION.md` |
| Security/retention | `T21_R2_SECURITY_RETENTION_AND_PRIVACY_SPECIFICATION.md` |

## 3. End-to-end lifecycle

| Stage | Durable record | Transaction | Idempotency | Failure/recovery | User status |
|---|---|---|---|---|---|
| 1 request | request row | T1 | request_key | retry | accepted |
| 2 request identity | request_key | T1 | chat/message/command | duplicate policy D6 | duplicate/queued |
| 3 duplicate policy | job row | T1 | request_key | D6 mechanism | queued/existing |
| 4 job create | `jobs` | T1 | job_id | retry | queued |
| 5 claim | `jobs` | T2 | job_id+generation | stale claim rejected | running |
| 6 provider attempt | `provider_observations` | T3 | request_key+attempt | UNKNOWN/RETRY | running |
| 7 observation archive | snapshot/manifest | T3 | observation_id | orphan recovery | running |
| 8 input manifest | `input_manifests` | T4 | run_id | EVIDENCE_MISSING | running |
| 9 snapshot publish | manifest/snapshot | T3/T4 | snapshot_id | fail closed | running |
| 10 normalize | `run_inputs` | T4 | run_id | retry/new run | running |
| 11 validate | `run_inputs` | T4 | run_id | fail/abstain | running |
| 12 routing evidence | `run_versions` | T4 | run_id | fail | running |
| 13 qualification | `run_qualification` | T5 | run_id | abstain/fail | running |
| 14 valuation | `run_results` | T5 | run_id+model | no partial complete | running |
| 15 assumptions/results | run tables | T5 | run_id | rollback T5 | running |
| 16 audit event | `audit_events` | T5 | event_id | chain verify | running |
| 17 job completion | `jobs` | T5 | job_id+generation | stale reject | completed |
| 18 outbox | `delivery_outbox` | T5 | delivery_id | retry | completed/pending |
| 19 delivery | outbox update | T6 | delivery_id | retry | delivered/pending |
| 20 ack/unknown | outbox | T6 | delivery_id | duplicate marker | delivered/unknown |
| 21 replay | read-only replay | none | run_id | EVIDENCE_MISSING | N/A |
| 22 backup/restore | backup generation | backup | generation_id | restore check | N/A |

Stages 13–18 are one transaction T5: qualification, results, audit, job completion,
and outbox creation cannot split. Network/model work occurs outside DB transactions.

## 4. Qualification preservation

Mandatory sequence: evidence → PIT → qualification → persist qualification → only
eligible runs calculate → T5 persists result/outbox → delivery. A persistence
failure before T5 commit means no durable qualified result; the job is
`FAILED_PERSISTENCE`/`UNKNOWN_OUTCOME` and must not be reported as qualified.

## 5. Deployment boundary

One process per DB; CLI and bot share the same lock; multiple DB connections inside
that process allowed; multiple concurrent jobs serialized by one worker. Multi-
instance/network-mounted DB unsupported.

## 6. Process ownership protocol (P1-1)

Platform support matrix:

| Platform | Mechanism | Supported |
|---|---|---|
| Linux/macOS POSIX local FS | `fcntl.flock(LOCK_EX|LOCK_NB)` on lock file | Yes |
| Windows local NTFS | `msvcrt.locking` one-byte exclusive range | Yes, after test |
| Network-mounted FS | advisory lock semantics unreliable | No |
| Containers sharing DB volume | one process only; no multi-container | No |

Acquisition:

1. `open(lock_path, O_CREAT|O_RDWR, 0600)` (file may pre-exist; existence is not
   ownership).
2. Attempt non-blocking exclusive OS lock.
3. On failure: exit `SINGLE_INSTANCE_LOCK_HELD`; do not open DB.
4. On success: write metadata (PID, process start time from OS, hostname, boot ID,
   DB path, lock version); `fsync` file; `fsync` parent directory where supported.
5. Keep the OS lock for process lifetime; release on normal exit.

Ownership: the kernel lock is authoritative. PID alone is not. Stale metadata is
ignored; a crashed process releases the OS lock automatically. If the OS lock is
held but metadata is unreadable, startup fails closed and requires operator
inspection; no automatic stale-lock deletion. Manual recovery: verify no process
owns the lock, archive the old lock file, start one process. PID reuse cannot
create a false owner because ownership is the kernel lock, not the metadata PID.

CLI and Telegram bot use the same lock path and DB; both acquire before DB open.
Deployment restarts must stop the old process before starting the new one. A
second process cannot open the DB.

## 7. Limits

Design only; no runtime evidence. D1–D6 block implementation.

**T21 R2 TARGET ARCHITECTURE DESIGN COMPLETE.**
