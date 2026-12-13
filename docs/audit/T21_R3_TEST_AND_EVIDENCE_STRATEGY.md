# T21 REVISION 3 — TEST AND EVIDENCE STRATEGY

Revision: **R3**
Supersedes: R2 test strategy
Role B findings addressed: P1-1–P1-16; P2-1–P2-9
Authoritative subsystem: canonical test registry
Implementation authorization: **NONE**

No tests are executed by R3. Every test ID referenced by R3 exists exactly once
below.

## Canonical test registry

| Test ID | Objective | Requirement | Control | Preconditions | Failure injection | Expected durable state | Expected audit | Pass/fail | Evidence |
|---|---|---|---|---|---|---|---|---|---|
| T-LOCK-01 | concurrent startup | R3-LOCK-01 | named lock | no holder | two processes | one holds; second exits | lock event | second no DB write | lock log |
| T-LOCK-02 | lock replacement | R3-LOCK-01 | named lock | holder active | replace metadata/path | holder unaffected; second denied | lock event | no second DB | log |
| T-LOCK-03 | crash recovery | R3-LOCK-01 | named lock | holder killed | crash | startup fails until recovery | recovery event | no auto-steal | log |
| T-LOCK-04 | PID reuse/stale | R3-LOCK-01 | named lock | fake PID | reuse | ownership by kernel object | lock event | no false owner | log |
| T-LOCK-05 | unsupported FS/permission | R3-LOCK-01 | platform check | network/permission | startup | exit nonzero | error | no DB | log |
| T-SQL-01 | PRAGMA/FK | R3-SQLITE-01 | SQLite | DB open | assert | WAL/FULL/FK/busy | config | all set | dump |
| T-SQL-02 | busy timeout | R3-SQLITE-01 | SQLite | writer lock | contention | bounded retry/fail | error | no partial | log |
| T-SQL-03 | disk full | R3-SQLITE-01 | SQLite | ENOSPC | write | abort; FAILED_STORAGE | audit | no durable result | DB |
| T-SQL-04 | power loss | R3-SQLITE-01 | WAL | crash/reopen | crash | integrity/rollback | audit | consistent | check |
| T-REPRO-01 | complete replay | R3-REPRO-01 | run schema | complete record | replay | same deterministic output | replay event | hash match | hashes |
| T-REPRO-02 | rounding config | R3-REPRO-01 | run schema | changed rounding | replay | labeled difference | replay event | detected | hashes |
| T-REPRO-03 | FX/accounting | R3-REPRO-01 | run schema | changed FX/context | replay | difference detected | replay event | detected | hashes |
| T-AUD-01 | update/delete | R3-AUDIT-01 | triggers | completed run | SQL mutation | denied | audit | unchanged | DB |
| T-AUD-02 | checkpoint/truncate | R3-AUDIT-02 | checkpoints | chain | delete/truncate | verification fails | checkpoint | detected | checkpoint |
| T-OBS-01 | same response retry | R3-OBS-01 | observations | retry | duplicate | dedupe | observation | one logical | rows |
| T-OBS-02 | changed response | R3-OBS-01 | observations | correction | changed hash | new observation/run | audit | old run unchanged | rows |
| T-SNAP-01 | crash windows | R3-SNAP-01 | publish | kill at step | crash | orphan/missing detected | audit | no false complete | manifest |
| T-SNAP-02 | GC race | R3-GC-01 | refs | referenced | GC attempt | blocked | GC audit | no delete | refs |
| T-SNAP-03 | missing/corrupt | R3-SNAP-01 | manifest | remove/alter | corruption | EVIDENCE_MISSING | audit | no COMPLETED | run |
| T-FK-01 | orphan insert | R3-FK-01 | FKs | parent absent | insert child | FK violation | error | rejected | DB |
| T-BAK-01 | quiesced backup | R3-BACKUP-01 | backup | active writes | concurrent write | generation consistent | backup audit | membership/hash match | backup |
| T-BAK-02 | restore incomplete | R3-BACKUP-01 | restore | missing snapshot | restore | fails | restore audit | no silent loss | backup |
| T-JOB-01 | claim/duplicate | R3-JOB-01 | jobs | two claims | race | one winner | job audit | no double | jobs |
| T-JOB-02 | lease renewal | R3-JOB-01 | jobs | long run | pause | renew or stop | job audit | no stale commit | jobs |
| T-JOB-03 | stale commit | R3-JOB-01 | generation | expired | old commit | rejected | job audit | no overwrite | jobs |
| T-MIG-01 | migration failure | R3-MIG-01 | migration | mid-way | abort | rollback/forward | migration audit | version consistent | schema |
| T-MIG-02 | unsupported version | R3-MIG-02 | migration | fake version | startup | fail closed | error | no worker | log |
| T-QUAL-01 | qualification refusal | R3-QUAL-01 | gate | refused | run | no model/delivery | audit | abstained | audit |
| T-QUAL-02 | persistence failure | R3-QUAL-01 | T5 | T5 abort | crash | no durable qualified result | audit | failed persistence | job |
| T-TIME-01 | UTC/cutoff | R3-TIME-01 | timestamps | skew/DST | clock change | fail closed/correct | audit | PIT safe | rows |
| T-SEC-01 | access/redaction | R3-SEC-01 | access | unauthorized | access/log scan | denied/no secret | access audit | no leak | logs |
| T-RET-01 | retention/licence | R3-RET-01 | retention | raw disabled/expiry | delete/expiry | REPRO_DOWNGRADED or block | retention audit | no false replay | register |
| T-DUP-01 | D6 policy | R3-DUP-01 | D6 | duplicate | request | selected policy only | request audit | no hidden policy | outbox |
| T-STORE-01 | storage/outbox | R3-STORE-01 | quota | disk/backlog | fill | alert/fail closed | storage audit | no evidence delete | metrics |
| T-TRACE-01 | traceability | R3-TRACE-01 | matrix | all findings | audit | all mapped | review | no dangling | matrix |

## Evidence

Each test retains test ID, code/schema version, fixture/seed, DB rows, hashes,
expected/actual state, audit IDs, pass/fail, operator notes. No test result is
claimed without execution.

**T21 R3 TEST AND EVIDENCE STRATEGY COMPLETE.**
