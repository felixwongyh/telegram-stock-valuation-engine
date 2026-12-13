# T21 REVISION 5 — TEST AND EVIDENCE STRATEGY

Revision: **R5**
Supersedes: R4 test strategy
Role B findings addressed: P0-1, P1-5–P1-9, P2-4–P2-6
Authoritative subsystem: canonical test registry
Implementation authorization: **NONE**

No tests are executed. All tests are SPECIFIED / NOT IMPLEMENTED / NOT EXECUTED / NO PASS CLAIM.

| Test ID | Objective | Preconditions | Injection | Expected | Evidence |
|---|---|---|---|---|---|
| T-LOCK-11 | cross-netns same local DB | two netns, same lock inode | start both | one flock owner | lock log |
| T-LOCK-12 | cross-mount/container shared volume | same local inode | start both | one flock owner | lock log |
| T-LOCK-13 | path TOCTOU/symlink | symlink/replace | start | O_NOFOLLOW/fstat rejects | error |
| T-LOCK-14 | fork/descriptor inheritance | fork without exec | child holds fd | child closes; lock not bypassed | fd log |
| T-LOCK-15 | Windows ACL/session | D10 config | second session/ACL | deny | lock log |
| T-LOCK-16 | lock pre-creation DoS | pre-created lock | start | fail closed | error |
| T-BAK-07 | writer reads OPEN before QUIESCING | active writer | race | writer commits before QUIESCING; no after | DB state |
| T-BAK-08 | writer after QUIESCING | QUIESCING committed | write | WRITE_BLOCKED | DB state |
| T-BAK-09 | marker collision/replay | existing marker | crash/restart | RECOVERY_REQUIRED; no valid incomplete | marker/DB |
| T-GC-04 | GC before membership | backup QUIESCING | GC attempt | denied | GC log |
| T-GC-05 | GC after membership | membership committed | GC attempt | denied by membership | GC log |
| T-GC-06 | deletion crash matrix | each crash point | kill | matrix action; no unsafe delete | DB/quarantine |
| T-POL-02 | D3 undecided | raw path | request | POLICY_BLOCKED | policy log |
| T-POL-03 | D9 undecided | sensitive path | request | POLICY_BLOCKED | policy log |
| T-POL-04 | existing cache/shadow | pre-existing raw | startup/migration | quarantine/report | policy log |
| T-SQL-01 | PRAGMA/FK | DB | assert | WAL/FULL/FK | dump |
| T-SQL-02 | busy/ENOSPC | contention/full | write | retry/fail closed | error |
| T-REPRO-01 | replay | complete record | replay | deterministic match | hashes |
| T-AUD-01 | mutation | completed run | update/delete | denied | audit |
| T-AUD-02 | truncation | chain | delete/recompute | local inconsistency | checkpoint |
| T-OBS-01 | changed provider | retry | changed hash | new observation/run | rows |
| T-SNAP-01 | publish crash | each step | kill | orphan/missing detected | manifest |
| T-FK-01 | orphan insert | missing parent | insert | FK violation | DB |
| T-BAK-01 | backup/restore | active writes | crash | consistent generation | backup |
| T-JOB-01 | claim/lease | duplicate/stale | race | one winner/reject stale | jobs |
| T-MIG-01 | migration failure | abort | crash | rollback/forward | schema |
| T-QUAL-01 | qualification/persistence | refusal/T5 abort | run | no false qualified | audit |
| T-TIME-01 | UTC/cutoff | clock skew | change | fail closed | audit |
| T-SEC-01 | access/redaction | unauthorized | access/log | denied/no secret | audit |
| T-RET-01 | retention/licence | raw disabled/expiry | delete | downgrade/block | register |
| T-DUP-01 | D6 | duplicate | request | selected policy only | outbox |
| T-STORE-01 | storage/outbox | fill | quota | fail closed | metrics |
| T-TRACE-01 | traceability | all findings | audit | all mapped | matrix |

**T21 R5 TEST AND EVIDENCE STRATEGY COMPLETE.**
