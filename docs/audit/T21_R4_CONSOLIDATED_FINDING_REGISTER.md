# T21 REVISION 4 — CONSOLIDATED FINDING REGISTER

Revision: **R4**
Supersedes: R3 consolidated register
Role B findings addressed: all first/second/third/fourth-review findings
Authoritative subsystem: historical finding status
Implementation authorization: **NONE**

| ID | First seen | Issue | Current status | R4 control |
|---|---|---|---|---|
| P1-1 | Review 1 | single-instance lock | RESOLVED IN DESIGN | abstract socket/mutex |
| P1-2 | Review 1 | SQLite durability | RESOLVED IN DESIGN | PRAGMA contract |
| P1-3 | Review 1 | reproducibility | RESOLVED IN DESIGN | replay schema |
| P1-4 | Review 1 | audit integrity | RESOLVED IN DESIGN | Mode A checkpoints |
| P1-5 | Review 1 | provider observations | RESOLVED IN DESIGN | immutable observations |
| P1-6 | Review 1 | snapshot consistency | RESOLVED IN DESIGN | publish protocol |
| P1-7 | Review 1 | job lifecycle | RESOLVED IN DESIGN | state machine/lease |
| P1-8 | Review 1 | retention/licensing | OWNER DECISION REQUIRED | D3/T-POL-01 |
| P1-9 | Review 2 | FK integrity | RESOLVED IN DESIGN | full FKs |
| P1-10 | Review 2 | snapshot GC | RESOLVED IN DESIGN | lifecycle/backup refs |
| P1-11 | Review 2 | backup consistency | RESOLVED IN DESIGN | durable state machine |
| P1-12 | Review 2 | long-running jobs | RESOLVED IN DESIGN | renewal/max runtime |
| P1-13 | Review 2 | clock/UTC | RESOLVED IN DESIGN | timestamp contract |
| P1-14 | Review 2 | security/privacy | OWNER DECISION REQUIRED | D9/T-POL-01 |
| P1-15 | Review 3 | backup membership | RESOLVED IN DESIGN | backup_snapshot_members |
| P1-16 | Review 3 | audit checkpoints | RESOLVED IN DESIGN | Mode A checkpoints |
| P2-1 | Review 1 | migration/rollback | RESOLVED IN DESIGN | migration plan |
| P2-2 | Review 1 | traceability | RESOLVED IN DESIGN | canonical matrix |
| P2-3 | Review 1 | duplicate /val | OWNER DECISION REQUIRED | D6/T-DUP-01 |
| P2-4 | Review 2 | migration versioning | RESOLVED IN DESIGN | schema_version |
| P2-5 | Review 2 | storage/outbox | RESOLVED IN DESIGN | quota/backlog |
| P2-6 | Review 2 | qualification persistence | RESOLVED IN DESIGN | T5/no false qualified |
| P2-7 | Review 2 | traceability new controls | RESOLVED IN DESIGN | matrix |
| P2-8 | Review 3 | missing T-RET-01 | RESOLVED IN DESIGN | canonical registry |
| P2-9 | Review 3 | encryption decision | OWNER DECISION REQUIRED | D9 |
| P0-1 | Review 4 | semaphore unlink bypass | RESOLVED IN DESIGN | abstract socket/mutex |
| R4-P1-1 | Review 4 | backup state not durable | RESOLVED IN DESIGN | backup state machine |
| R4-P1-2 | Review 4 | GC deletion recovery | RESOLVED IN DESIGN | intent/quarantine |
| R4-P1-3 | Review 4 | audit trust overclaim | RESOLVED IN DESIGN | Mode A limitation |
| R4-P1-4 | Review 4 | D3/D9 gate order | OWNER DECISION REQUIRED | pre-capture policy gate |
| R4-P2-1 | Review 4 | adversarial tests | RESOLVED IN DESIGN | T-LOCK/T-BAK additions |
| R4-P2-2 | Review 4 | Windows lock | RESOLVED IN DESIGN | mutex ACL |
| R4-P2-3 | Review 4 | completion marker | RESOLVED IN DESIGN | marker protocol |

No previous finding was dropped or renumbered. P1-8, P1-14, P2-3, P2-9 and
R4-P1-4 remain owner-dependent and safely gated.

**T21 R4 CONSOLIDATED FINDING REGISTER COMPLETE.**
