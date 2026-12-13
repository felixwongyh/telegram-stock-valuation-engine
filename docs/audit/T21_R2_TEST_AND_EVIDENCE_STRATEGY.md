# T21 REVISION 2 — TEST AND EVIDENCE STRATEGY

Revision: **R2**
Supersedes: R1 test strategy
Role B findings addressed: all P1/P2 findings
Authoritative subsystem: test/evidence design
Implementation authorization: **NONE**

No tests are executed by R2.

## 1. Test matrix

| Test ID | Objective | Injection | Expected | Evidence |
|---|---|---|---|---|
| T-LOCK-01 | simultaneous start | two processes | one lock; second exits | lock metadata |
| T-LOCK-02 | crash/release | kill holder | OS lock released; restart | process log |
| T-LOCK-03 | PID reuse | fake metadata | owner identity mismatch | lock audit |
| T-LOCK-04 | stale/unsupported FS | stale lock/network mount | refuse startup | error |
| T-SQL-01 | PRAGMAs/FK | assert connection | WAL/FULL/FK/busy | PRAGMA dump |
| T-SQL-02 | busy timeout | lock writer | bounded retry/fail | DB log |
| T-SQL-03 | disk full | ENOSPC | abort; no durable result | job/DB status |
| T-SQL-04 | power-loss model | crash/reopen | integrity/rollback | integrity check |
| T-REPRO-01 | complete replay | raw+versions+seed | same deterministic output | hashes |
| T-REPRO-02 | changed rounding | changed config | different labeled result | run rows |
| T-REPRO-03 | FX/accounting | changed FX/context | replay difference detected | run rows |
| T-AUD-01 | update/delete | SQL attempt | trigger denies | audit |
| T-AUD-02 | chain tamper/truncate | edit/delete event | verification fails | checkpoint |
| T-OBS-01 | same response retry | duplicate GET | dedupe | observation |
| T-OBS-02 | changed response | provider correction | new observation/run | hashes |
| T-SNAP-01 | crash windows | kill at each step | orphan/missing detected | manifest |
| T-SNAP-02 | GC race | delete referenced | GC blocked | refs/audit |
| T-SNAP-03 | missing/corrupt | remove/alter file | EVIDENCE_MISSING | run status |
| T-JOB-01 | claim/duplicate | two claims | one winner | jobs |
| T-JOB-02 | lease renewal | pause worker | renew or stop | lease rows |
| T-JOB-03 | stale commit | expired generation | commit rejected | job/audit |
| T-BAK-01 | active-write backup | concurrent writes | generation-consistent | manifest |
| T-BAK-02 | restore incomplete | remove snapshot | restore fails | backup record |
| T-MIG-01 | migration failure | abort mid-way | rollback/forward | schema_version |
| T-MIG-02 | unsupported version | fake version | fail closed | startup error |
| T-QUAL-01 | qualification refusal | refused evidence | no models/delivery | audit |
| T-QUAL-02 | persistence failure | T5 abort | no durable qualified result | job status |
| T-TIME-01 | UTC/cutoff | clock skew/DST | fail closed or correct UTC | timestamps |
| T-SEC-01 | access/redaction | unauthorized/log scan | denied/no secret | access audit |
| T-DUP-01 | D6 policy | duplicate request | selected policy only | outbox/job |
| T-STORE-01 | backlog/disk | fill outbox/disk | alert/fail closed | metrics |
| T-TRACE-01 | traceability | matrix audit | every finding mapped | matrix |

## 2. Evidence per test

Test ID, code/schema version, fixture/seed, DB rows, observation/snapshot hashes,
expected vs actual status, audit event IDs, pass/fail, operator notes.

## 3. Coverage

Every P1-1–P1-14 and P2-1–P2-7 maps to at least one test in
`T21_R2_FINDING_TRACEABILITY_MATRIX.md`. Passing tests would not prove financial
correctness or production compliance.

**T21 R2 TEST AND EVIDENCE STRATEGY COMPLETE.**
