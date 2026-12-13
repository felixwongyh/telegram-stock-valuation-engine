# T21 REVISION 3 — CONSOLIDATED FINDING REGISTER

Revision: **R3**
Supersedes: R2 finding register
Role B findings addressed: all first/second/third-review findings
Authoritative subsystem: historical finding status
Implementation authorization: **NONE**

| ID | First seen | Issue | Current status | R3 control |
|---|---|---|---|---|
| P1-1 | Review 1 | single-instance lock | RESOLVED IN DESIGN | named OS lock |
| P1-2 | Review 1 | SQLite durability | RESOLVED IN DESIGN | PRAGMA/transaction contract |
| P1-3 | Review 1 | reproducibility | RESOLVED IN DESIGN | field-level schema |
| P1-4 | Review 1 | audit immutability | RESOLVED IN DESIGN | triggers/checkpoints |
| P1-5 | Review 1 | provider observations | RESOLVED IN DESIGN | immutable observations |
| P1-6 | Review 1 | snapshot consistency | RESOLVED IN DESIGN | publish protocol |
| P1-7 | Review 1 | job lifecycle | RESOLVED IN DESIGN | state machine/lease |
| P1-8 | Review 1 | retention/licensing | OWNER DECISION REQUIRED | D3/T-RET-01 |
| P1-9 | Review 2 | FK integrity | RESOLVED IN DESIGN | full FK schema |
| P1-10 | Review 2 | snapshot GC | RESOLVED IN DESIGN | lifecycle/backup refs |
| P1-11 | Review 2 | backup consistency | RESOLVED IN DESIGN | quiesced generation |
| P1-12 | Review 2 | long-running jobs | RESOLVED IN DESIGN | renewal/max runtime |
| P1-13 | Review 2 | clock/UTC | RESOLVED IN DESIGN | timestamp contract |
| P1-14 | Review 2 | security/privacy | RESOLVED IN DESIGN | access/redaction; D9 mode gate |
| P1-15 | Review 3 | backup membership | RESOLVED IN DESIGN | backup_snapshot_members |
| P1-16 | Review 3 | audit checkpoints | RESOLVED IN DESIGN | audit_checkpoints |
| P2-1 | Review 1 | migration/rollback | RESOLVED IN DESIGN | migration plan |
| P2-2 | Review 1 | traceability | RESOLVED IN DESIGN | canonical matrix |
| P2-3 | Review 1 | duplicate /val | OWNER DECISION REQUIRED | D6/T-DUP-01 |
| P2-4 | Review 2 | migration versioning | RESOLVED IN DESIGN | schema_version |
| P2-5 | Review 2 | storage/outbox | RESOLVED IN DESIGN | quota/backlog |
| P2-6 | Review 2 | qualification persistence | RESOLVED IN DESIGN | T5/no false qualified |
| P2-7 | Review 2 | traceability new controls | RESOLVED IN DESIGN | matrix |
| P2-8 | Review 3 | missing T-RET-01 | RESOLVED IN DESIGN | canonical registry |
| P2-9 | Review 3 | encryption decision | OWNER DECISION REQUIRED | D9 |

## Reopened findings

None. R3 changes do not invalidate a previously resolved control.

## New findings

No new finding ID beyond P1-15/P1-16/P2-8/P2-9 from the third review.

**T21 R3 CONSOLIDATED FINDING REGISTER COMPLETE.**
