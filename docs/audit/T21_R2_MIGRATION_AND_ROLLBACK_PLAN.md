# T21 REVISION 2 — MIGRATION AND ROLLBACK PLAN

Revision: **R2**
Supersedes: R1 roadmap migration notes
Role B findings addressed: P2-1, P2-4
Authoritative subsystem: schema migration/versioning
Implementation authorization: **NONE**

## 1. Migration model

`schema_version(version INTEGER PRIMARY KEY, migration_id TEXT UNIQUE, applied_at,
app_version, status)`; one row per applied migration. Migration runner holds the
same OS process lock and an exclusive DB transaction. No migration runs while a
worker is active.

Ordering: `V001 baseline` → `V002 runs/observations` → `V003 jobs/outbox` →
`V004 audit/backup` → `V005 indexes/FKs`. Each migration has `up` and, where safe,
`down`; immutable audit/run data is never rewritten.

## 2. Per-migration requirements

| Version | Preconditions | Changes | Failure | Rollback/forward |
|---|---|---|---|---|
| V001 | empty DB | schema_version, baseline tables | no partial commit | delete new DB |
| V002 | V001 | runs/inputs/versions/observations/manifests | transaction abort | down if no data; else forward |
| V003 | V002 | jobs/outbox/delivery attempts | transaction abort | down if no data; else forward |
| V004 | V003 | audit/backup generations | transaction abort | down if no data; else forward |
| V005 | V004 | FKs/indexes/triggers | transaction abort | rebuild indexes; forward |

## 3. Failure and restart

- Migration transaction failure: rollback to prior version; DB remains usable.
- Process crash during migration: startup reads schema_version; incomplete
  migration is marked `FAILED_MIGRATION`; no worker starts.
- Partial migration is never treated as complete.
- Unsupported schema version: fail closed; restore known version.
- Forward recovery required when immutable records already exist; do not claim
  down-migration is safe after writes.

## 4. Verification

After migration: `integrity_check`, `foreign_key_check`, table/index counts,
schema_version exact, sample FK/orphan checks. Migration audit event records
version, checksum, app version, operator.

## 5. Data preservation

Pre-migration backup required. Historical runs/snapshots/audit are read-only;
migrations may add columns/indexes but not rewrite protected rows. If a migration
would violate immutability, it is rejected and a new schema version/table is used.

**T21 R2 MIGRATION AND ROLLBACK PLAN COMPLETE.**
