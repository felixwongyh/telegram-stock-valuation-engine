# T21 REVISION 5 — MIGRATION AND ROLLBACK PLAN

Revision: **R5**
Supersedes: R4 migration plan
Role B findings addressed: P2-1, P2-4
Authoritative subsystem: schema migration/versioning
Implementation authorization: **NONE**

`schema_version(version PK, migration_id UNIQUE, applied_at, app_version, status)`. Migrations run under the lock, exclusive DB transaction, no worker.

V001 baseline → V002 runs/observations → V003 jobs/outbox → V004 audit/checkpoints → V005 backup state/membership → V006 policy/deletion states → V007 indexes/triggers.

| Version | Preconditions | Changes | Failure | Rollback/forward |
|---|---|---|---|---|
| V001 | empty | schema_version/base | no partial | delete DB |
| V002 | V001 | runs/inputs/versions/observations/manifests | rollback | down if no data; else forward |
| V003 | V002 | jobs/outbox/attempts | rollback | down if no data; else forward |
| V004 | V003 | audit/checkpoints | rollback | down if no data; else forward |
| V005 | V004 | backup generations/members | rollback | down if no data; else forward |
| V006 | V005 | storage policy/deletion | rollback | down if no data; else forward |
| V007 | V006 | FKs/indexes/triggers | rollback | forward rebuild |

Failure: rollback to prior version; crash → `FAILED_MIGRATION`, no worker; unsupported version → fail closed; forward recovery after immutable data. Pre-migration backup required; protected rows never rewritten. Verification: integrity/FK/schema/orphan checks.

**T21 R5 MIGRATION AND ROLLBACK PLAN COMPLETE.**
