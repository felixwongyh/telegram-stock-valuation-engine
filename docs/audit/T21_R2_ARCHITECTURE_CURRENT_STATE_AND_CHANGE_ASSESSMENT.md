# T21 REVISION 2 — CURRENT STATE AND CHANGE ASSESSMENT

Revision: **R2**
Supersedes: T21 original and R1 current-state assessment
Role B findings addressed: all P1-1–P1-14 and P2-1–P2-7 (context)
Authoritative subsystem: current-state baseline; target design is authoritative elsewhere
Implementation authorization: **NONE**

## 1. Baseline

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Worktree | Pre-existing audit changes preserved; R2 docs added |
| Source/tests/CI | No changes |

## 2. Verified current architecture

- `ValuationPipeline.run` is in-process: provider → normalize → validate → classify → models → analysis → report (`telegram_bot/telegram_bot.py:105-270`).
- Telegram handlers call the pipeline directly (`telegram_bot.py:375-402`); no durable job/run store.
- `main.py` exposes `bot`, `demo`, `demo_fast`; no process lock (`main.py:64-150`).
- Local JSON cache uses temp file + `os.replace`, TTL/freeze (`data/providers.py:260-306`, `1535-1585`).
- Shadow snapshots exist for benchmark/evidence but are not production-run records (`data/shadow_snapshot.py:27-45`).
- No SQL DB, queue, outbox, external CAS, anchor, identity ledger, KMS/HSM dependency.

## 3. R2 change summary

R2 turns R1's conceptual amendments into a coherent specification set:

- Process ownership protocol with platform support matrix.
- SQLite durability/backup/restore contract.
- Complete reproducibility and audit schema.
- Immutable provider observations and run binding.
- Snapshot publication/GC and DB/snapshot consistency.
- Job lifecycle with lease renewal and stale-worker fencing.
- Foreign-key integrity.
- Retention/licensing and security controls.
- Migration/rollback and test traceability.

## 4. Authoritative document map

| Subsystem | Authoritative R2 document |
|---|---|
| Current state | this document |
| Requirements/necessity | `T21_R2_REQUIREMENTS_AND_NECESSITY_MATRIX.md` |
| Target/lifecycle | `T21_R2_TARGET_ARCHITECTURE_DESIGN.md` |
| Schema/FKs | `T21_R2_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md` |
| Durability/backup | `T21_R2_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md` |
| Snapshot/GC | `T21_R2_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md` |
| Jobs/outbox | `T21_R2_JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION.md` |
| Reproducibility/audit | `T21_R2_REPRODUCIBILITY_AND_AUDIT_SPECIFICATION.md` |
| Security/retention | `T21_R2_SECURITY_RETENTION_AND_PRIVACY_SPECIFICATION.md` |
| Migration | `T21_R2_MIGRATION_AND_ROLLBACK_PLAN.md` |
| Tests | `T21_R2_TEST_AND_EVIDENCE_STRATEGY.md` |
| Roadmap | `T21_R2_IMPLEMENTATION_ROADMAP.md` |
| Owner decisions | `T21_R2_OWNER_DECISION_REGISTER.md` |
| Finding mapping | `T21_R2_FINDING_TRACEABILITY_MATRIX.md` |
| Change log | `T21_R2_REMEDIATION_CHANGELOG.md` |

## 5. Limits

No implementation exists. The current application remains the pre-R2 single-process service. R2 is a design package only.

**T21 R2 CURRENT STATE AND CHANGE ASSESSMENT COMPLETE.**
