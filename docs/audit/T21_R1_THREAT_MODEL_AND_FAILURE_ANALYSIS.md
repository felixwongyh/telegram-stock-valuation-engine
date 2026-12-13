# T21 REVISION 1 — THREAT MODEL AND FAILURE ANALYSIS

Revision: **R1**
Supersedes: `T21_THREAT_MODEL_AND_FAILURE_ANALYSIS.md`
Role B findings addressed: P1-1, P1-2, P1-4, P1-5, P1-6, P1-7, P1-8
Implementation authorization: **NONE**

## 1. Trust boundaries

| Boundary | Risk | R1 control |
|---|---|---|
| Telegram user → bot | Duplicate/malformed requests | Request key, validation, duplicate response |
| Bot/CLI → SQLite | Two processes, lock contention | OS lock, one-process boundary |
| Bot → providers | Timeout, stale/changed data | Immutable observations, retry policy |
| App → snapshot filesystem | Partial write/orphan/corruption | Temp+fsync+rename+manifest |
| App → Telegram | Unknown/partial delivery | Outbox, at-least-once, duplicate marker |
| Operator → DB/backups | History rewrite/rollback | DB restrictions, audit chain, restore check |
| Provider licence | Unauthorized retention | Conditional retention register |

## 2. New R1 failure scenarios

| # | Scenario | Impact | Detection | Recovery | Stop? |
|---|---|---|---|---|---|
| R1-1 | CLI starts while bot holds DB lock | Two writers/duplicate runs | Lock acquisition fails | Second process exits nonzero | Yes |
| R1-2 | Stale lock after crash | Startup blocked | PID/boot/start-time mismatch | Manual verify no process; remove lock | Yes |
| R1-3 | SQLite busy timeout exhausted | Write fails | `SQLITE_BUSY` | Bounded retry, then fail run | No |
| R1-4 | Power loss after commit | Possible lost recent write if unsafe synchronous | `PRAGMA integrity_check`/missing rows | Restore verified backup | If integrity fails |
| R1-5 | WAL checkpoint failure/disk full | DB unusable | disk/checkpoint error | Stop writes; restore/space | Yes |
| R1-6 | Completed run updated/deleted | Audit corruption | trigger/permission denial | Restore; create correction | Yes |
| R1-7 | Provider retry returns changed data | Silent input replacement | response hash mismatch | New observation + new run | No |
| R1-8 | Snapshot written, DB commit crashes | Orphan snapshot | manifest scan | quarantine/delete only after audit | No |
| R1-9 | DB row references missing snapshot | Unreplayable run | startup/replay check | mark `EVIDENCE_MISSING`; abstain | If publishing |
| R1-10 | Hash mismatch on snapshot | Corrupt evidence | SHA-256 mismatch | fail closed; restore | Yes |
| R1-11 | Stale worker resumes after lease | Overwrites newer result | lease generation mismatch | reject commit; requeue | Yes |
| R1-12 | Duplicate job claim | Duplicate valuation | atomic claim unique | one winner; loser rereads | No |
| R1-13 | Telegram ack lost | Duplicate message | outbox unknown | retry with duplicate marker | No |
| R1-14 | Backup during active writes | Inconsistent DB/snapshot | backup manifest check | stop writes / SQLite backup API | Yes |
| R1-15 | Restore with incomplete snapshot set | Unreplayable history | manifest/DB reconciliation | fail restore; require evidence | Yes |
| R1-16 | Retention expiry removes raw evidence | Replay impossible | retention audit | mark run `REPRO_DOWNGRADED` | No |
| R1-17 | Provider licence prohibits storage | Legal violation | licensing register | do not retain raw; minimal evidence | Yes |
| R1-18 | Qualification bypassed by persistence path | False qualified report | execution-order test | reject run; audit | Yes |

## 3. Stop conditions

Stop and abstain when:

- DB lock cannot be acquired.
- DB integrity or snapshot hash fails.
- Required raw/normalized evidence is missing for a completed run.
- Qualification refuses a required input.
- Restore would lower the run high-water mark without reconciliation.
- Provider licence forbids the planned retention.

## 4. Unknown outcomes

- Provider GET timeout is an unknown read, not a failed valuation; retry is safe.
- Telegram delivery is unknown/at-least-once; duplicate is tolerated and marked.
- No external financial mutation exists; external CAS/fencing is not required now.
- A changed provider response creates a new observation and a new run.

**T21 R1 THREAT MODEL AND FAILURE ANALYSIS COMPLETE.**
