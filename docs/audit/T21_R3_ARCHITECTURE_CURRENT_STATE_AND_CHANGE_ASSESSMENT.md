# T21 REVISION 3 — CURRENT STATE AND CHANGE ASSESSMENT

Revision: **R3**
Supersedes: T21 original/R1/R2 current-state assessment
Role B findings addressed: third-review P1-1–P1-16, P2-1–P2-9 (context)
Authoritative subsystem: current-state baseline; target/schema/backup documents are authoritative for design
Implementation authorization: **NONE**

## Baseline

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Worktree | Pre-existing audit changes preserved; R3 docs added |
| Source/tests/CI | No changes |

## Verified current architecture

`ValuationPipeline.run` is in-process (`telegram_bot/telegram_bot.py:105-270`); Telegram handlers call it directly (`:375-402`); `main.py` exposes bot and CLI (`:64-150`); local JSON cache uses temp+`os.replace` (`data/providers.py:1535-1585`); shadow snapshots are benchmark evidence, not production run records; no SQL DB/job/outbox/external CAS/anchor/identity ledger/KMS dependency.

## R3 changes

R3 resolves the third-review gaps:

- One authoritative OS-native named lock protocol (no lock-file inode authority).
- One authoritative quiesced backup protocol (no “exclusive OR online” choice).
- Schema/prose reconciliation for all replay inputs.
- Durable `audit_checkpoints`.
- `backup_snapshot_members` and GC backup protection.
- D9 encryption-at-rest decision and safe modes.
- Canonical test registry with T-RET-01.
- Consolidated finding register.

## Authoritative document map

| Concern | R3 document |
|---|---|
| Target/lifecycle | `T21_R3_TARGET_ARCHITECTURE_DESIGN.md` |
| Schema/FKs | `T21_R3_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md` |
| Durability/backup | `T21_R3_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md` |
| Snapshot/GC | `T21_R3_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md` |
| Jobs/outbox | `T21_R3_JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION.md` |
| Repro/audit | `T21_R3_REPRODUCIBILITY_AND_AUDIT_SPECIFICATION.md` |
| Security/retention/encryption | `T21_R3_SECURITY_RETENTION_AND_ENCRYPTION_SPECIFICATION.md` |
| Migration | `T21_R3_MIGRATION_AND_ROLLBACK_PLAN.md` |
| Tests | `T21_R3_TEST_AND_EVIDENCE_STRATEGY.md` |
| Roadmap | `T21_R3_IMPLEMENTATION_ROADMAP.md` |
| Owner decisions | `T21_R3_OWNER_DECISION_REGISTER.md` |
| Traceability | `T21_R3_FINDING_TRACEABILITY_MATRIX.md` |
| Consolidated findings | `T21_R3_CONSOLIDATED_FINDING_REGISTER.md` |
| Changelog | `T21_R3_REMEDIATION_CHANGELOG.md` |

No implementation exists; R3 is design only.

**T21 R3 CURRENT STATE AND CHANGE ASSESSMENT COMPLETE.**
