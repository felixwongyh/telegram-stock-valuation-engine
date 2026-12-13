# T21 REVISION 4 — THREAT MODEL AND FAILURE ANALYSIS

Revision: **R4**
Supersedes: R3 threat model
Role B findings addressed: P0-1, P1-1–P1-4, P2-1–P2-3
Authoritative subsystem: threat/failure analysis
Implementation authorization: **NONE**

## Trust boundaries

Telegram user, bot/CLI, OS lock namespace, SQLite DB/WAL, snapshot filesystem, providers, delivery, operator/backups, vendor licence, encryption policy.

## Failure matrix

| ID | Scenario | Control | Stop? |
|---|---|---|---|
| F-01 | two processes, lock bypass | Linux abstract socket / Windows mutex ACL | yes |
| F-02 | crash while holding lock | kernel releases socket/mutex | yes until restart |
| F-03 | SQLite busy/ENOSPC | bounded retry; stop writes | yes |
| F-04 | power loss | WAL/FULL/integrity/restore | if corrupt |
| F-05 | backup crash before durable state | `backup_generations` REQUESTED | yes until recovery |
| F-06 | GC vs backup copy | membership before copy | yes |
| F-07 | GC crash after rename | QUARANTINED reconciliation | yes |
| F-08 | audit chain rewrite | Mode A only; no independent anchor | yes if trust needed |
| F-09 | raw data before D3/D9 | policy gate fails closed | yes |
| F-10 | changed provider response | new observation/run | no |
| F-11 | stale worker | lease generation | yes |
| F-12 | Telegram ack loss | outbox unknown/duplicate | no |
| F-13 | qualification persistence failure | T5 no durable result | yes |
| F-14 | clock drift | UTC/clock checks | yes if cutoff |
| F-15 | migration failure | version/rollback/forward | yes |
| F-16 | storage/outbox exhaustion | quota/headroom/dead-letter | yes |
| F-17 | backup completion marker mismatch | recovery required | yes |
| F-18 | snapshot deletion DB/FS split | intent/quarantine | yes |

## Stop conditions

Stop/abstain on lock failure, integrity failure, missing evidence, backup/GC inconsistency, D3/D9 prohibition, qualification failure, or security incident.

**T21 R4 THREAT MODEL AND FAILURE ANALYSIS COMPLETE.**
