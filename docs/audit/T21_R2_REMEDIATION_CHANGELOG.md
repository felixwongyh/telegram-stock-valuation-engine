# T21 REVISION 2 — REMEDIATION CHANGELOG

Revision: **R2**
Supersedes: R1 remediation changelog
Role B findings addressed: all 21 findings
Authoritative subsystem: remediation status
Implementation authorization: **NONE**

## 1. P1 findings

| Finding | Status | Resolution |
|---|---|---|
| P1-1 | RESOLVED IN DESIGN | OS lock protocol, metadata, stale recovery, platform matrix |
| P1-2 | RESOLVED IN DESIGN | SQLite PRAGMA/transaction/disk-full contract |
| P1-3 | RESOLVED IN DESIGN | Complete run evidence and reproducibility levels |
| P1-4 | RESOLVED IN DESIGN | DB triggers/permissions + audit hash chain |
| P1-5 | RESOLVED IN DESIGN | Immutable observations; changed hash → new run |
| P1-6 | RESOLVED IN DESIGN | Snapshot publication/crash recovery protocol |
| P1-7 | RESOLVED IN DESIGN | Job state machine + claim/lease/generation |
| P1-8 | OWNER DECISION REQUIRED | Retention hierarchy; D3 licensing not verified |
| P1-9 | RESOLVED IN DESIGN | Full FK/index schema |
| P1-10 | RESOLVED IN DESIGN | Snapshot lifecycle/GC guards |
| P1-11 | RESOLVED IN DESIGN | Backup generation consistency |
| P1-12 | RESOLVED IN DESIGN | Lease renewal/max runtime/stale fencing |
| P1-13 | RESOLVED IN DESIGN | UTC/timestamp/clock semantics |
| P1-14 | RESOLVED IN DESIGN | Data classification/access/redaction |

## 2. P2 findings

| Finding | Status | Resolution |
|---|---|---|
| P2-1 | RESOLVED IN DESIGN | Migration sequencing/rollback/forward |
| P2-2 | RESOLVED IN DESIGN | Canonical traceability matrix |
| P2-3 | OWNER DECISION REQUIRED | D6 mechanism; no hard-coded policy |
| P2-4 | RESOLVED IN DESIGN | schema_version/migration ownership |
| P2-5 | RESOLVED IN DESIGN | Storage/outbox exhaustion/fail-closed |
| P2-6 | RESOLVED IN DESIGN | Qualification persistence failure behavior |
| P2-7 | RESOLVED IN DESIGN | Traceability includes new controls |

## 3. Unresolved / limitations

- D1–D8 remain UNDECIDED; D1–D6 block implementation.
- P1-8/D3 licensing not verified.
- No implementation/runtime tests exist.
- Numerical bit-for-bit determinism not claimed.
- Privileged admin can bypass local DB/hash protections; external non-repudiation
  not provided.
- Multi-instance unsupported.

## 4. Cross-document consistency

Authoritative map in `T21_R2_TARGET_ARCHITECTURE_DESIGN.md`; schema/FK in
`T21_R2_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md`; snapshot in
`T21_R2_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md`; job/outbox in
`T21_R2_JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION.md`; backup in
`T21_R2_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md`; retention/security in
`T21_R2_SECURITY_RETENTION_AND_PRIVACY_SPECIFICATION.md`.

**T21 R2 REMEDIATION CHANGELOG COMPLETE.**
