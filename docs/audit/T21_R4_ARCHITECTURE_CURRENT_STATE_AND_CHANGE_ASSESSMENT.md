# T21 REVISION 4 — CURRENT STATE AND CHANGE ASSESSMENT

Revision: **R4**
Supersedes: T21 original/R1/R2/R3 current-state assessment
Role B findings addressed: fourth-review P0-1, P1-1–P1-4, P2-1–P2-3
Authoritative subsystem: current-state baseline; target/schema/backup documents are authoritative for design
Implementation authorization: **NONE**

## Baseline

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Worktree | Pre-existing audit changes preserved; R4 docs added |
| Source/tests/CI | No changes |

## Verified current architecture

`ValuationPipeline.run` is in-process (`telegram_bot/telegram_bot.py:105-270`); Telegram handlers call it directly (`:375-402`); `main.py` exposes bot/CLI (`:64-150`); local JSON cache uses temp+`os.replace` (`data/providers.py:1535-1585`); shadow snapshots are benchmark evidence, not production run records; no SQL DB/job/outbox/external CAS/anchor/identity ledger/KMS.

## R4 changes

R4 replaces the rejected POSIX semaphore with a Linux abstract Unix-domain socket lock (kernel-owned, no pathname/unlink authority) and a Windows named mutex with explicit ACL. It adds a durable backup state machine, membership-before-copy ordering, recoverable GC deletion, explicit audit trust modes, and D3/D9 gates before any raw capture.

## Authoritative document map

| Concern | R4 document |
|---|---|
| Target/lifecycle/lock | `T21_R4_TARGET_ARCHITECTURE_DESIGN.md` |
| Schema/FKs | `T21_R4_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md` |
| Durability/backup | `T21_R4_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md` |
| Snapshot/GC | `T21_R4_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md` |
| Jobs/outbox | `T21_R4_JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION.md` |
| Repro/audit | `T21_R4_REPRODUCIBILITY_AND_AUDIT_SPECIFICATION.md` |
| Security/retention/encryption | `T21_R4_SECURITY_RETENTION_AND_ENCRYPTION_SPECIFICATION.md` |
| Migration | `T21_R4_MIGRATION_AND_ROLLBACK_PLAN.md` |
| Tests | `T21_R4_TEST_AND_EVIDENCE_STRATEGY.md` |
| Roadmap | `T21_R4_IMPLEMENTATION_ROADMAP.md` |
| Owner decisions | `T21_R4_OWNER_DECISION_REGISTER.md` |
| Traceability | `T21_R4_FINDING_TRACEABILITY_MATRIX.md` |
| Consolidated findings | `T21_R4_CONSOLIDATED_FINDING_REGISTER.md` |
| Changelog | `T21_R4_REMEDIATION_CHANGELOG.md` |

No implementation exists; R4 is design only.

**T21 R4 CURRENT STATE AND CHANGE ASSESSMENT COMPLETE.**
