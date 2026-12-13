# T21 REVISION 4 — MIGRATION AND ROLLBACK PLAN

Revision: **R4**
Supersedes: R3 migration plan
Role B findings addressed: P2-1, P2-4
Authoritative subsystem: schema migration/versioning
Implementation authorization: **NONE**

## Version model

`schema_version(version PK, migration_id UNIQUE, applied_at, app_version, status)`.
Migrations run under the same named lock, exclusive DB transaction, no worker.

Order: V001 baseline → V002 runs/observations → V003 jobs/outbox → V004 audit/
checkpoints → V005 backup state/membership → V006 storage policy/deletion states
→ V007 indexes/triggers. Each has `up`; `down` only when no immutable data exists.

| Version | Preconditions | Changes | Failure | Rollback/forward |
|---|---|---|---|---|
| V001 | empty DB | schema_version/base | no partial commit | delete DB |
| V002 | V001 | runs/inputs/versions/observations/manifests | rollback | down if no data; else forward |
| V003 | V002 | jobs/outbox/attempts | rollback | down if no data; else forward |
| V004 | V003 | audit/checkpoints | rollback | down if no data; else forward |
| V005 | V004 | backup generations/members | rollback | down if no data; else forward |
| V006 | V005 | storage policy/deletion | rollback | down if no data; else forward |
| V007 | V006 | FKs/indexes/triggers | rollback | forward rebuild |

Failure: rollback to prior version; crash → `FAILED_MIGRATION`, no worker;
unsupported version → fail closed; forward recovery required after immutable data.
Verification: `integrity_check`, `foreign_key_check`, schema version, orphan checks.
Pre-migration backup required; protected rows never rewritten.

**T21 R4 MIGRATION AND ROLLBACK PLAN COMPLETE.**
