# T21 REVISION 5 — CURRENT STATE AND CHANGE ASSESSMENT

Revision: **R5**
Supersedes: T21 original/R1/R2/R3/R4 current-state assessment
Role B findings addressed: fifth-review P0-1, P1-5–P1-9, P2-4–P2-6
Authoritative subsystem: current-state baseline; target/schema/backup documents are authoritative for design
Implementation authorization: **NONE**

## Baseline

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Worktree | Pre-existing audit changes preserved; R5 docs added |
| Source/tests/CI | No changes |

## Current architecture

`ValuationPipeline.run` is in-process (`telegram_bot/telegram_bot.py:105-270`); Telegram handlers call it directly (`:375-402`); `main.py` exposes bot/CLI (`:64-150`); local JSON cache uses temp+`os.replace` (`data/providers.py:1535-1585`); shadow snapshots are benchmark evidence, not production run records; no SQL DB/job/outbox/external CAS/anchor/identity ledger/KMS.

## R5 changes

R5 replaces the network-namespace-scoped abstract socket with a provisioned local lock-file inode protected by `openat`/`O_NOFOLLOW`/`fstat` and `flock`, plus a configurable Windows mutex ACL mode. It adds `BEGIN IMMEDIATE` writer admission, exact QUIESCING/QUIESCED predicates, a backup/GC barrier, a deletion reconciliation table, and a first-class policy-gate lifecycle stage.

## Authoritative map

Target/lock: `T21_R5_TARGET_ARCHITECTURE_DESIGN.md`; schema: `T21_R5_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md`; backup: `T21_R5_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md`; snapshot/GC: `T21_R5_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md`; jobs/outbox: `T21_R5_JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION.md`; repro/audit: `T21_R5_REPRODUCIBILITY_AND_AUDIT_SPECIFICATION.md`; security: `T21_R5_SECURITY_RETENTION_AND_ENCRYPTION_SPECIFICATION.md`; migration: `T21_R5_MIGRATION_AND_ROLLBACK_PLAN.md`; tests: `T21_R5_TEST_AND_EVIDENCE_STRATEGY.md`; roadmap: `T21_R5_IMPLEMENTATION_ROADMAP.md`; owner: `T21_R5_OWNER_DECISION_REGISTER.md`; traceability: `T21_R5_FINDING_TRACEABILITY_MATRIX.md`; consolidated: `T21_R5_CONSOLIDATED_FINDING_REGISTER.md`; changelog: `T21_R5_REMEDIATION_CHANGELOG.md`.

No implementation exists; R5 is design only.

**T21 R5 CURRENT STATE AND CHANGE ASSESSMENT COMPLETE.**
