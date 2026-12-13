# T21 REVISION 4 — FINDING TRACEABILITY MATRIX

Revision: **R4**
Supersedes: R3 traceability
Role B findings addressed: all historical and fourth-review findings
Authoritative subsystem: finding-to-control-to-test mapping
Implementation authorization: **NONE**

| Finding | Review | Requirement | Control | Test | Acceptance | Status |
|---|---|---|---|---|---|---|
| P1-1 | 1/2/3 | R4-LOCK-01 | abstract socket/mutex | T-LOCK-01–10 | second process denied | RESOLVED IN DESIGN |
| P1-2 | 1/2/3 | R4-SQLITE-01 | WAL/FULL/FK | T-SQL-01–04 | no partial durable result | RESOLVED IN DESIGN |
| P1-3 | 1/2/3 | R4-REPRO-01 | replay schema | T-REPRO-01–03 | complete fields | RESOLVED IN DESIGN |
| P1-4 | 1/2/3 | R4-AUDIT-01 | Mode A checkpoints | T-AUD-01–03 | limited guarantee stated | RESOLVED IN DESIGN |
| P1-5 | 1/2/3 | R4-OBS-01 | observations | T-OBS-01/02 | changed hash new run | RESOLVED IN DESIGN |
| P1-6 | 1/2/3 | R4-SNAP-01 | publish protocol | T-SNAP-01/03 | no false complete | RESOLVED IN DESIGN |
| P1-7 | 1/2/3 | R4-JOB-01 | job lifecycle | T-JOB-01–03 | stale rejected | RESOLVED IN DESIGN |
| P1-8 | 1/2/3 | R4-RET-01 | D3 gate | T-RET-01/T-POL-01 | raw blocked until D3 | OWNER DECISION REQUIRED |
| P1-9 | 2/3 | R4-FK-01 | FKs | T-FK-01 | orphan rejected | RESOLVED IN DESIGN |
| P1-10 | 2/3 | R4-GC-01 | GC lifecycle | T-SNAP-02/T-GC-02/03 | no referenced delete | RESOLVED IN DESIGN |
| P1-11 | 2/3 | R4-BACKUP-01 | quiesced backup | T-BAK-01–06 | generation consistent | RESOLVED IN DESIGN |
| P1-12 | 2/3 | R4-JOB-01 | lease renewal | T-JOB-02/03 | renew/reject | RESOLVED IN DESIGN |
| P1-13 | 2/3 | R4-TIME-01 | UTC/clock | T-TIME-01 | fail closed | RESOLVED IN DESIGN |
| P1-14 | 2/3 | R4-SEC-01 | access/D9 gate | T-SEC-01/T-POL-01 | no sensitive leak | OWNER DECISION REQUIRED |
| P1-15 | 3 | R4-FK-01 | backup membership | T-BAK-06 | membership enforced | RESOLVED IN DESIGN |
| P1-16 | 3 | R4-AUDIT-01 | checkpoints | T-AUD-02/03 | local limit stated | RESOLVED IN DESIGN |
| P2-1 | 1/2/3 | R4-MIG-01 | migration | T-MIG-01/02 | no partial schema | RESOLVED IN DESIGN |
| P2-2 | 1/2/3 | R4-TRACE-01 | matrix | T-TRACE-01 | all mapped | RESOLVED IN DESIGN |
| P2-3 | 1/2/3 | R4-DUP-01 | D6 mechanism | T-DUP-01 | no hidden policy | OWNER DECISION REQUIRED |
| P2-4 | 2/3 | R4-MIG-02 | schema version | T-MIG-02 | fail closed | RESOLVED IN DESIGN |
| P2-5 | 2/3 | R4-STORE-01 | quota/backlog | T-STORE-01 | fail closed | RESOLVED IN DESIGN |
| P2-6 | 2/3 | R4-QUAL-01 | T5 | T-QUAL-01/02 | no false qualified | RESOLVED IN DESIGN |
| P2-7 | 2/3 | R4-TRACE-01 | new controls | T-TRACE-01 | no dangling | RESOLVED IN DESIGN |
| P2-8 | 3 | R4-TRACE-01 | T-RET-01 | T-RET-01 | test exists | RESOLVED IN DESIGN |
| P2-9 | 3 | R4-SEC-01 | D9 | T-POL-01 | sensitive mode gated | OWNER DECISION REQUIRED |
| P0-1 | 4 | R4-LOCK-01 | abstract socket/mutex | T-LOCK-06–10 | unlink/recreate denied | RESOLVED IN DESIGN |
| R4-P1-1 | 4 | R4-BACKUP-01 | durable backup state | T-BAK-03–06 | state before quiesce | RESOLVED IN DESIGN |
| R4-P1-2 | 4 | R4-GC-01 | deletion recovery | T-GC-02/03 | recoverable | RESOLVED IN DESIGN |
| R4-P1-3 | 4 | R4-AUDIT-01 | Mode A | T-AUD-03 | limitation stated | RESOLVED IN DESIGN |
| R4-P1-4 | 4 | R4-POLICY-01 | D3/D9 gate | T-POL-01 | raw blocked | OWNER DECISION REQUIRED |
| R4-P2-1 | 4 | R4-TEST-01 | adversarial tests | T-LOCK-06–10/T-BAK-03–06 | tests exist | RESOLVED IN DESIGN |
| R4-P2-2 | 4 | R4-LOCK-02 | Windows ACL | T-LOCK-09 | session denied | RESOLVED IN DESIGN |
| R4-P2-3 | 4 | R4-BACKUP-02 | completion marker | T-BAK-05 | no incomplete valid | RESOLVED IN DESIGN |

All test IDs exist in `T21_R4_TEST_AND_EVIDENCE_STRATEGY.md`.

**T21 R4 FINDING TRACEABILITY MATRIX COMPLETE.**
