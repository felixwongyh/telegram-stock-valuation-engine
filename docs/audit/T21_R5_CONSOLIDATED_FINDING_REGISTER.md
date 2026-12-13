# T21 REVISION 5 — CONSOLIDATED FINDING REGISTER

Revision: **R5**
Supersedes: R4 consolidated register
Role B findings addressed: all first–fifth review findings
Authoritative subsystem: historical finding status
Implementation authorization: **NONE**

| ID | First seen | Issue | Status | R5 control |
|---|---|---|---|---|
| P1-1 | 1 | single-instance lock | RESOLVED IN DESIGN | lock-file inode/flock |
| P1-2 | 1 | SQLite durability | RESOLVED IN DESIGN | PRAGMA contract |
| P1-3 | 1 | reproducibility | RESOLVED IN DESIGN | replay schema |
| P1-4 | 1 | audit integrity | RESOLVED IN DESIGN | Mode A |
| P1-5 | 1 | provider observations | RESOLVED IN DESIGN | immutable observations |
| P1-6 | 1 | snapshot consistency | RESOLVED IN DESIGN | publish protocol |
| P1-7 | 1 | job lifecycle | RESOLVED IN DESIGN | jobs/lease |
| P1-8 | 1 | retention/licensing | OWNER-DEPENDENT | D3 |
| P1-9 | 2 | FK integrity | RESOLVED IN DESIGN | FKs |
| P1-10 | 2 | snapshot GC | RESOLVED IN DESIGN | GC barrier |
| P1-11 | 2 | backup consistency | RESOLVED IN DESIGN | durable state |
| P1-12 | 2 | long-running jobs | RESOLVED IN DESIGN | renewal |
| P1-13 | 2 | clock/UTC | RESOLVED IN DESIGN | timestamp contract |
| P1-14 | 2 | security/privacy | OWNER-DEPENDENT | D9 |
| P1-15 | 3 | backup membership | RESOLVED IN DESIGN | membership |
| P1-16 | 3 | audit checkpoints | RESOLVED IN DESIGN | checkpoints |
| P2-1 | 1 | migration/rollback | RESOLVED IN DESIGN | migration plan |
| P2-2 | 1 | traceability | RESOLVED IN DESIGN | matrix |
| P2-3 | 1 | duplicate /val | OWNER-DEPENDENT | D6 |
| P2-4 | 2 | migration versioning | RESOLVED IN DESIGN | schema_version |
| P2-5 | 2 | storage/outbox | RESOLVED IN DESIGN | quota/backlog |
| P2-6 | 2 | qualification persistence | RESOLVED IN DESIGN | T5 |
| P2-7 | 2 | traceability new controls | RESOLVED IN DESIGN | matrix |
| P2-8 | 3 | missing T-RET-01 | RESOLVED IN DESIGN | registry |
| P2-9 | 3 | encryption decision | OWNER-DEPENDENT | D9 |
| P0-1 | 4/5 | lock bypass | RESOLVED IN DESIGN | lock-file inode |
| R4-P1-1 | 4 | backup state | RESOLVED IN DESIGN | state machine |
| R4-P1-2 | 4 | deletion recovery | RESOLVED IN DESIGN | matrix |
| R4-P1-3 | 4 | audit trust | RESOLVED IN DESIGN | Mode A |
| R4-P1-4 | 4 | D3/D9 gate | OWNER-DEPENDENT | policy stage |
| R4-P2-1 | 4 | adversarial tests | RESOLVED IN DESIGN | registry |
| R4-P2-2 | 4 | Windows lock | OWNER-DEPENDENT (D10) | ACL contract |
| R4-P2-3 | 4 | completion marker | RESOLVED IN DESIGN | marker protocol |
| P1-5 (R5) | 5 | TOCTOU/fork | RESOLVED IN DESIGN | openat/fstat/atfork |
| P1-6 (R5) | 5 | writer drain | RESOLVED IN DESIGN | BEGIN IMMEDIATE |
| P1-7 (R5) | 5 | GC race | RESOLVED IN DESIGN | GC barrier |
| P1-8 (R5) | 5 | deletion recovery | RESOLVED IN DESIGN | matrix |
| P1-9 (R5) | 5 | policy gate | OWNER-DEPENDENT | policy stage |
| P2-4 (R5) | 5 | Windows ACL | OWNER-DEPENDENT (D10) | SDDL contract |
| P2-5 (R5) | 5 | marker | RESOLVED IN DESIGN | marker protocol |
| P2-6 (R5) | 5 | tests | RESOLVED IN DESIGN | registry |

No finding was dropped or renumbered. Owner-dependent findings are safely gated.

**T21 R5 CONSOLIDATED FINDING REGISTER COMPLETE.**
