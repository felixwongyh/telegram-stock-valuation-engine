# T21 REVISION 3 — MIGRATION AND ROLLBACK PLAN

Revision: **R3**
Supersedes: R2 migration plan
Role B findings addressed: P2-1, P2-4
Authoritative subsystem: schema migration/versioning
Implementation authorization: **NONE**

## 1. Version model

`schema_version(version PK, migration_id UNIQUE, applied_at, app_version, status)`.
Migrations run under the same named process lock, exclusive DB transaction, no
worker active.

Order: V001 baseline → V002 runs/observations → V003 jobs/outbox → V004 audit/
checkpoints → V005 backup membership/FKs → V006 indexes/triggers. Each has `up`
and, where safe, `down`; immutable records are never rewritten.

## 2. Requirements per migration

| Version | Preconditions | Changes | Failure | Rollback/forward |
|---|---|---|---|---|
| V001 | empty DB | schema_version/base | no partial commit | delete DB |
| V002 | V001 | runs/inputs/versions/observations/manifests | rollback | down if no data; else forward |
| V003 | V002 | jobs/outbox/attempts | rollback | down if no data; else forward |
| V004 | V003 | audit events/checkpoints | rollback | down if no data; else forward |
| V005 | V004 | backup generations/members | rollback | down if no data; else forward |
| V006 | V005 | FKs/indexes/triggers | rollback | forward rebuild |

## 3. Failure/recovery

Migration transaction failure → rollback to prior version. Crash → `FAILED_MIGRATION`,
no worker. Unsupported version → fail closed. Forward recovery required after
immutable records exist; do not claim down-migration is safe after writes.

## 4. Verification

`integrity_check`, `foreign_key_check`, table/index counts, schema_version exact,
orphan checks, sample backup membership. Migration audit event records version,
checksum, app version, operator.

## 5. Preservation

Pre-migration backup required. Historical runs/snapshots/audit are read-only;
migrations add columns/indexes but do not rewrite protected rows. If a migration
would violate immutability, reject and use a new table/version.

**T21 R3 MIGRATION AND ROLLBACK PLAN COMPLETE.**
