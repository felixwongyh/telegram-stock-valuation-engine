# T21 REVISION 5 — FINDING TRACEABILITY MATRIX

Revision: **R5**
Supersedes: R4 traceability
Role B findings addressed: all historical and fifth-review findings
Authoritative subsystem: finding-to-control-to-test mapping
Implementation authorization: **NONE**

| Finding | Review | Requirement | Control | Test | Status |
|---|---|---|---|---|---|
| P1-1 | 1/2/3 | R5-LOCK-01 | lock-file inode/flock | T-LOCK-11–14 | RESOLVED IN DESIGN |
| P1-2 | 1/2/3 | R5-SQLITE-01 | WAL/FULL/FK | T-SQL-01/02 | RESOLVED IN DESIGN |
| P1-3 | 1/2/3 | R5-REPRO-01 | replay schema | T-REPRO-01 | RESOLVED IN DESIGN |
| P1-4 | 1/2/3 | R5-AUDIT-01 | Mode A | T-AUD-01/02 | RESOLVED IN DESIGN |
| P1-5 | 1/2/3 | R5-OBS-01 | observations | T-OBS-01 | RESOLVED IN DESIGN |
| P1-6 | 1/2/3 | R5-SNAP-01 | publish protocol | T-SNAP-01 | RESOLVED IN DESIGN |
| P1-7 | 1/2/3 | R5-JOB-01 | jobs/lease | T-JOB-01 | RESOLVED IN DESIGN |
| P1-8 | 1/2/3 | R5-RET-01 | D3 gate | T-RET-01/T-POL-02 | OWNER-DEPENDENT |
| P1-9 | 2/3 | R5-FK-01 | FKs | T-FK-01 | RESOLVED IN DESIGN |
| P1-10 | 2/3 | R5-GC-01 | GC barrier | T-GC-04/05 | RESOLVED IN DESIGN |
| P1-11 | 2/3 | R5-BACKUP-01 | durable backup | T-BAK-01/07/08 | RESOLVED IN DESIGN |
| P1-12 | 2/3 | R5-JOB-01 | lease renewal | T-JOB-01 | RESOLVED IN DESIGN |
| P1-13 | 2/3 | R5-TIME-01 | UTC/clock | T-TIME-01 | RESOLVED IN DESIGN |
| P1-14 | 2/3 | R5-SEC-01 | D9 gate | T-POL-03 | OWNER-DEPENDENT |
| P1-15 | 3 | R5-FK-01 | membership | T-GC-05 | RESOLVED IN DESIGN |
| P1-16 | 3 | R5-AUDIT-01 | checkpoints | T-AUD-02 | RESOLVED IN DESIGN |
| P2-1 | 1/2/3 | R5-MIG-01 | migration | T-MIG-01 | RESOLVED IN DESIGN |
| P2-2 | 1/2/3 | R5-TRACE-01 | matrix | T-TRACE-01 | RESOLVED IN DESIGN |
| P2-3 | 1/2/3 | R5-DUP-01 | D6 | T-DUP-01 | OWNER-DEPENDENT |
| P2-4 | 2/3 | R5-MIG-02 | schema version | T-MIG-01 | RESOLVED IN DESIGN |
| P2-5 | 2/3 | R5-STORE-01 | quota/backlog | T-STORE-01 | RESOLVED IN DESIGN |
| P2-6 | 2/3 | R5-QUAL-01 | T5 | T-QUAL-01 | RESOLVED IN DESIGN |
| P2-7 | 2/3 | R5-TRACE-01 | new controls | T-TRACE-01 | RESOLVED IN DESIGN |
| P2-8 | 3 | R5-TRACE-01 | T-RET-01 | T-RET-01 | RESOLVED IN DESIGN |
| P2-9 | 3 | R5-SEC-01 | D9 | T-POL-03 | OWNER-DEPENDENT |
| P0-1 | 4/5 | R5-LOCK-01 | lock-file inode | T-LOCK-11–16 | RESOLVED IN DESIGN |
| R4-P1-1 | 4 | R5-BACKUP-01 | durable state | T-BAK-07/08 | RESOLVED IN DESIGN |
| R4-P1-2 | 4 | R5-GC-02 | deletion recovery | T-GC-06 | RESOLVED IN DESIGN |
| R4-P1-3 | 4 | R5-AUDIT-01 | Mode A | T-AUD-02 | RESOLVED IN DESIGN |
| R4-P1-4 | 4 | R5-POLICY-01 | D3/D9 gate | T-POL-02/03 | OWNER-DEPENDENT |
| R4-P2-1 | 4 | R5-TEST-01 | adversarial tests | T-LOCK-11–16 | RESOLVED IN DESIGN |
| R4-P2-2 | 4 | R5-LOCK-03 | Windows ACL | T-LOCK-15 | OWNER-DEPENDENT (D10) |
| R4-P2-3 | 4 | R5-BACKUP-02 | marker | T-BAK-09 | RESOLVED IN DESIGN |
| P1-5 (R5) | 5 | R5-LOCK-02 | TOCTOU/fork | T-LOCK-13/14 | RESOLVED IN DESIGN |
| P1-6 (R5) | 5 | R5-BACKUP-01 | writer admission | T-BAK-07/08 | RESOLVED IN DESIGN |
| P1-7 (R5) | 5 | R5-GC-01 | GC barrier | T-GC-04/05 | RESOLVED IN DESIGN |
| P1-8 (R5) | 5 | R5-GC-02 | deletion recovery | T-GC-06 | RESOLVED IN DESIGN |
| P1-9 (R5) | 5 | R5-POLICY-01 | policy stage | T-POL-02–04 | OWNER-DEPENDENT |
| P2-4 (R5) | 5 | R5-LOCK-03 | Windows ACL | T-LOCK-15 | OWNER-DEPENDENT (D10) |
| P2-5 (R5) | 5 | R5-BACKUP-02 | marker | T-BAK-09 | RESOLVED IN DESIGN |
| P2-6 (R5) | 5 | R5-TEST-01 | tests | registry | RESOLVED IN DESIGN |

All test IDs exist in `T21_R5_TEST_AND_EVIDENCE_STRATEGY.md`.

**T21 R5 FINDING TRACEABILITY MATRIX COMPLETE.**
