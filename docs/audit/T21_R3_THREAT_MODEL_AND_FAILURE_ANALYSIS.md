# T21 REVISION 3 — THREAT MODEL AND FAILURE ANALYSIS

Revision: **R3**
Supersedes: R2 threat model
Role B findings addressed: P1-1–P1-16; P2-1–P2-9
Authoritative subsystem: threat/failure analysis
Implementation authorization: **NONE**

## Trust boundaries

Telegram user, bot/CLI, OS lock namespace, SQLite DB/WAL, snapshot filesystem,
providers, Telegram delivery, operator/backups, vendor licence, encryption key
custody (D9).

## Failure matrix

| ID | Scenario | Control | Stop? |
|---|---|---|---|
| F-01 | two processes, pathname lock replacement | OS-native named lock, not file path | yes |
| F-02 | PID reuse/stale lock | named lock ownership + manual stale recovery | yes |
| F-03 | SQLite busy/disk full | bounded retry; ENOSPC stop writes | yes |
| F-04 | power loss | WAL/FULL + integrity check/restore | if corrupt |
| F-05 | backup active writes | quiesced backup generation | yes until backup boundary |
| F-06 | snapshot orphan/missing | manifest/ref checks | yes |
| F-07 | GC vs backup | backup_snapshot_members guard | yes |
| F-08 | audit chain truncation | audit_checkpoints verification | yes |
| F-09 | changed provider response | new observation/run | no |
| F-10 | stale worker | lease generation fencing | yes |
| F-11 | long run lease expiry | renewal/max runtime | no/stop |
| F-12 | Telegram ack loss | outbox unknown/duplicate marker | no |
| F-13 | qualification persistence failure | T5 no durable result | yes |
| F-14 | clock drift | UTC/clock checks | yes if cutoff |
| F-15 | raw retention without licence | D3 fail-closed | yes |
| F-16 | encryption not approved | D9 blocks sensitive mode | yes |
| F-17 | migration failure | version/rollback/forward | yes |
| F-18 | storage/outbox exhaustion | quota/headroom/dead-letter | yes |
| F-19 | sensitive data leak | classification/access/redaction | yes |
| F-20 | backup restore incomplete | generation/membership/hash check | yes |

## Stop conditions

Stop/abstain on lock failure, integrity failure, missing evidence, backup/GC
inconsistency, qualification failure, D3/D9 prohibition, or security incident.

**T21 R3 THREAT MODEL AND FAILURE ANALYSIS COMPLETE.**
