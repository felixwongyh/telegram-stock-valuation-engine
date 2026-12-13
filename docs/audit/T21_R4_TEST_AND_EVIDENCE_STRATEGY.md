# T21 REVISION 4 — TEST AND EVIDENCE STRATEGY

Revision: **R4**
Supersedes: R3 test strategy
Role B findings addressed: P0-1, P1-1–P1-4, P2-1–P2-3
Authoritative subsystem: canonical test registry
Implementation authorization: **NONE**

No tests are executed. Every test ID below exists exactly once.

| Test ID | Objective | Requirement | Injection | Expected durable state | Audit evidence | Pass criterion |
|---|---|---|---|---|---|---|
| T-LOCK-01 | simultaneous startup | R4-LOCK-01 | two processes | one lock owner; second exits | lock event | no second DB open |
| T-LOCK-02 | crash while held | R4-LOCK-01 | kill owner | kernel releases lock | recovery event | restart acquires |
| T-LOCK-03 | path aliases/symlink | R4-LOCK-01 | symlink/relative | same directory inode lock | lock event | second denied |
| T-LOCK-04 | PID reuse | R4-LOCK-01 | fake PID | lock independent of PID | lock event | no false owner |
| T-LOCK-05 | permission/unsupported | R4-LOCK-01 | deny/network | exit nonzero | error | no DB |
| T-LOCK-06 | POSIX unlink bypass | R4-LOCK-01 | unlink/recreate attempt | abstract name cannot be unlinked | lock event | second denied |
| T-LOCK-07 | lock-file rename | R4-LOCK-01 | rename metadata | ownership unaffected | lock event | second denied |
| T-LOCK-08 | CLI/bot concurrency | R4-LOCK-01 | both start | one owner | lock event | other exits |
| T-LOCK-09 | Windows ACL/session | R4-LOCK-02 | second session/ACL | mutex denied | lock event | no second DB |
| T-LOCK-10 | Windows abandoned | R4-LOCK-02 | kill owner | WAIT_ABANDONED recovery | recovery event | integrity check |
| T-SQL-01 | PRAGMA/FK | R4-SQLITE-01 | assert | WAL/FULL/FK/busy | config | all set |
| T-SQL-02 | busy timeout | R4-SQLITE-01 | lock writer | bounded retry/fail | error | no partial |
| T-SQL-03 | disk full | R4-SQLITE-01 | ENOSPC | FAILED_STORAGE | audit | no durable result |
| T-SQL-04 | power loss | R4-SQLITE-01 | crash/reopen | integrity/rollback | audit | consistent |
| T-REPRO-01 | complete replay | R4-REPRO-01 | replay | same deterministic output | replay | hash match |
| T-REPRO-02 | rounding config | R4-REPRO-01 | changed rounding | labeled difference | replay | detected |
| T-REPRO-03 | FX/accounting | R4-REPRO-01 | changed FX/context | difference detected | replay | detected |
| T-AUD-01 | update/delete | R4-AUDIT-01 | SQL mutation | denied | audit | unchanged |
| T-AUD-02 | checkpoint truncation | R4-AUDIT-01 | delete/truncate | inconsistency detected | checkpoint | detected |
| T-AUD-03 | local rewrite limitation | R4-AUDIT-01 | rewrite chain+checkpoint | Mode A cannot prove | audit note | documented limitation |
| T-OBS-01 | same response retry | R4-OBS-01 | duplicate | dedupe | observation | one logical |
| T-OBS-02 | changed response | R4-OBS-01 | correction | new observation/run | audit | old unchanged |
| T-SNAP-01 | publish crash windows | R4-SNAP-01 | kill at step | orphan/missing detected | audit | no false complete |
| T-SNAP-02 | GC refs | R4-GC-01 | referenced delete | blocked | GC audit | no delete |
| T-SNAP-03 | missing/corrupt | R4-SNAP-01 | remove/alter | EVIDENCE_MISSING | audit | no COMPLETED |
| T-GC-02 | GC quarantine crash | R4-GC-01 | crash after rename | QUARANTINED reconcile | GC audit | no loss |
| T-GC-03 | GC/backup race | R4-GC-01 | backup + GC | membership blocks | GC audit | no delete |
| T-FK-01 | orphan insert | R4-FK-01 | missing parent | FK violation | error | rejected |
| T-BAK-01 | quiesced backup | R4-BACKUP-01 | active writes | consistent generation | backup | hashes match |
| T-BAK-02 | restore incomplete | R4-BACKUP-01 | missing snapshot | restore fails | restore | no silent loss |
| T-BAK-03 | crash before membership | R4-BACKUP-01 | crash | REQUESTED/RECOVERY | backup | no valid backup |
| T-BAK-04 | crash after membership | R4-BACKUP-01 | crash | membership protects | backup | no GC delete |
| T-BAK-05 | marker atomicity | R4-BACKUP-02 | crash marker/DB | recovery required | backup | no incomplete valid |
| T-BAK-06 | backup/GC race | R4-BACKUP-01 | concurrent GC | blocked | backup | no missing bytes |
| T-JOB-01 | claim/duplicate | R4-JOB-01 | two claims | one winner | job | no double |
| T-JOB-02 | lease renewal | R4-JOB-01 | pause | renew or stop | job | no stale commit |
| T-JOB-03 | stale commit | R4-JOB-01 | expired | rejected | job | no overwrite |
| T-MIG-01 | migration failure | R4-MIG-01 | abort | rollback/forward | migration | version consistent |
| T-MIG-02 | unsupported version | R4-MIG-02 | fake version | fail closed | error | no worker |
| T-QUAL-01 | qualification refusal | R4-QUAL-01 | refused | no model/delivery | audit | abstained |
| T-QUAL-02 | persistence failure | R4-QUAL-01 | T5 abort | no durable qualified result | audit | failed persistence |
| T-TIME-01 | UTC/cutoff | R4-TIME-01 | clock skew | fail closed/correct | audit | PIT safe |
| T-SEC-01 | access/redaction | R4-SEC-01 | unauthorized | denied/no secret | access audit | no leak |
| T-RET-01 | retention/licence | R4-RET-01 | raw disabled/expiry | REPRO_DOWNGRADED/block | retention | no false replay |
| T-POL-01 | D3/D9 pre-capture | R4-POLICY-01 | undecided policy | POLICY_BLOCKED | policy audit | no raw write |
| T-DUP-01 | D6 policy | R4-DUP-01 | duplicate | selected policy only | request | no hidden policy |
| T-STORE-01 | storage/outbox | R4-STORE-01 | fill | alert/fail closed | storage | no evidence delete |
| T-TRACE-01 | traceability | R4-TRACE-01 | audit | all mapped | review | no dangling |

**T21 R4 TEST AND EVIDENCE STRATEGY COMPLETE.**
