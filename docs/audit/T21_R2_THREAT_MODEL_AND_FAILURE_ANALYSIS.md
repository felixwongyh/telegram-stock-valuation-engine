# T21 REVISION 2 — THREAT MODEL AND FAILURE ANALYSIS

Revision: **R2**
Supersedes: T21 original/R1 threat model
Role B findings addressed: P1-1–P1-14; P2-1–P2-7
Authoritative subsystem: threat and failure analysis
Implementation authorization: **NONE**

## 1. Trust boundaries

| Boundary | Threat | Control |
|---|---|---|
| Telegram user → bot | duplicate/malformed requests | request key, validation, D6 policy |
| Bot/CLI → SQLite | two processes | OS lock + one-process rule |
| App → providers | timeout/stale/changed data | immutable observations |
| App → snapshot storage | partial/orphan/corrupt | publish protocol + GC |
| App → Telegram | unknown/partial delivery | outbox + at-least-once |
| Operator → DB/backups | rewrite/rollback | triggers/hash chain/backup generation |
| Provider licence | unlawful retention | conditional retention register |

## 2. Failure scenarios

| ID | Scenario | Impact | Detection | Recovery | Stop? |
|---|---|---|---|---|---|
| F-01 | bot and CLI overlap | two writers | lock denial | second exits | yes |
| F-02 | stale lock metadata | startup blocked | owner identity mismatch | manual verified removal | yes |
| F-03 | SQLite busy timeout | write failure | `SQLITE_BUSY` | bounded retry/fail | no |
| F-04 | power loss after commit | durability risk | integrity check | restore verified backup | if corrupt |
| F-05 | disk full | DB/snapshot failure | ENOSPC | stop writes; free space/restore | yes |
| F-06 | WAL checkpoint failure | WAL growth | checkpoint error | stop writes | yes |
| F-07 | audit row update/delete | history corruption | trigger denial | restore/correction run | yes |
| F-08 | hash-chain truncation | undetected loss | checkpoint mismatch | quarantine/restore | yes |
| F-09 | provider changed data | silent input change | observation hash | new run | no |
| F-10 | provider timeout | unknown read | observation UNKNOWN | retry same key | no |
| F-11 | snapshot crash before DB | orphan | manifest scan | quarantine | no |
| F-12 | DB row missing snapshot | unreplayable | integrity check | EVIDENCE_MISSING | yes |
| F-13 | snapshot GC race | evidence loss | reference check | block GC | yes |
| F-14 | stale worker | overwrite | lease generation | reject commit | yes |
| F-15 | lease renewal failure | duplicate work | lease state | reclaim; old commit rejected | no |
| F-16 | Telegram ack loss | duplicate message | outbox unknown | retry with marker | no |
| F-17 | backup active writes | inconsistent set | generation/manifest | retry backup | yes |
| F-18 | restore incomplete | history loss | manifest check | fail restore | yes |
| F-19 | migration failure | partial schema | version check | rollback/forward | yes |
| F-20 | retention expiry | raw loss | retention audit | REPRO_DOWNGRADED | no |
| F-21 | licence prohibited | legal violation | register status | raw disabled | yes |
| F-22 | qualification persistence failure | false qualified | transaction status | no durable result | yes |
| F-23 | clock drift | bad lease/cutoff | UTC/clock checks | fail closed | yes |
| F-24 | sensitive data leak | privacy | access audit | incident response | yes |

## 3. Stop conditions

Stop/abstain on lock conflict, DB/snapshot integrity failure, qualification
failure, missing required evidence, restore mismatch, licence prohibition, or
security incident.

**T21 R2 THREAT MODEL AND FAILURE ANALYSIS COMPLETE.**
