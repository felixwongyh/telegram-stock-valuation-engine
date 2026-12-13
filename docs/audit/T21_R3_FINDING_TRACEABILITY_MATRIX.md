# T21 REVISION 3 — FINDING TRACEABILITY MATRIX

Revision: **R3**
Supersedes: R2 traceability
Role B findings addressed: all first/second/third-review findings
Authoritative subsystem: finding-to-control-to-test mapping
Implementation authorization: **NONE**

| Finding | Review | Requirement | Control | Test | Acceptance | Status |
|---|---|---|---|---|---|---|
| P1-1 | 1/2/3 | R3-LOCK-01 | named OS lock | T-LOCK-01–05 | second process cannot open DB | RESOLVED IN DESIGN |
| P1-2 | 1/2/3 | R3-SQLITE-01 | WAL/FULL/FK/busy | T-SQL-01–04 | no partial durable result | RESOLVED IN DESIGN |
| P1-3 | 1/2/3 | R3-REPRO-01 | replay schema | T-REPRO-01–03 | complete field match | RESOLVED IN DESIGN |
| P1-4 | 1/2/3 | R3-AUDIT-01 | triggers/hash chain | T-AUD-01/02 | mutation/tamper detected | RESOLVED IN DESIGN |
| P1-5 | 1/2/3 | R3-OBS-01 | observations | T-OBS-01/02 | changed hash → new run | RESOLVED IN DESIGN |
| P1-6 | 1/2/3 | R3-SNAP-01 | publish protocol | T-SNAP-01/03 | no incomplete complete | RESOLVED IN DESIGN |
| P1-7 | 1/2/3 | R3-JOB-01 | jobs/lease | T-JOB-01–03 | stale commit rejected | RESOLVED IN DESIGN |
| P1-8 | 1/2/3 | R3-RET-01 | retention/licence | T-RET-01 | raw disabled until D3 | OWNER DECISION REQUIRED |
| P1-9 | 2/3 | R3-FK-01 | FKs/indexes | T-FK-01 | orphan rejected | RESOLVED IN DESIGN |
| P1-10 | 2/3 | R3-GC-01 | lifecycle/GC | T-SNAP-02 | referenced not deleted | RESOLVED IN DESIGN |
| P1-11 | 2/3 | R3-BACKUP-01 | quiesced backup | T-BAK-01/02 | generation consistent | RESOLVED IN DESIGN |
| P1-12 | 2/3 | R3-JOB-01 | renewal/max runtime | T-JOB-02/03 | renew or reject | RESOLVED IN DESIGN |
| P1-13 | 2/3 | R3-TIME-01 | UTC/clock | T-TIME-01 | fail closed/correct | RESOLVED IN DESIGN |
| P1-14 | 2/3 | R3-SEC-01 | classification/access | T-SEC-01 | no leak | RESOLVED IN DESIGN |
| P1-15 | 3 | R3-FK-01 | backup membership | T-BAK-01/T-SNAP-02 | membership enforced | RESOLVED IN DESIGN |
| P1-16 | 3 | R3-AUDIT-02 | audit_checkpoints | T-AUD-02 | truncation detected | RESOLVED IN DESIGN |
| P2-1 | 1/2/3 | R3-MIG-01 | migration/rollback | T-MIG-01/02 | no partial schema | RESOLVED IN DESIGN |
| P2-2 | 1/2/3 | R3-TRACE-01 | matrix | T-TRACE-01 | all mapped | RESOLVED IN DESIGN |
| P2-3 | 1/2/3 | R3-DUP-01 | D6 mechanism | T-DUP-01 | no hidden policy | OWNER DECISION REQUIRED |
| P2-4 | 2/3 | R3-MIG-02 | schema version | T-MIG-02 | fail closed | RESOLVED IN DESIGN |
| P2-5 | 2/3 | R3-STORE-01 | quota/backlog | T-STORE-01 | fail closed | RESOLVED IN DESIGN |
| P2-6 | 2/3 | R3-QUAL-01 | T5 qualification | T-QUAL-01/02 | no false qualified | RESOLVED IN DESIGN |
| P2-7 | 2/3 | R3-TRACE-01 | new controls | T-TRACE-01 | no dangling | RESOLVED IN DESIGN |
| P2-8 | 3 | R3-TRACE-01 | T-RET-01 registry | T-RET-01 | test exists | RESOLVED IN DESIGN |
| P2-9 | 3 | R3-SEC-01 | D9 | T-SEC-01 | mode gated | OWNER DECISION REQUIRED |

## Dangling test check

Every test ID referenced above exists in `T21_R3_TEST_AND_EVIDENCE_STRATEGY.md`.
`T-RET-01` exists exactly once. No test ID has conflicting definitions.

**T21 R3 FINDING TRACEABILITY MATRIX COMPLETE.**
