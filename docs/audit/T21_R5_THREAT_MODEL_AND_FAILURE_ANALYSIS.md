# T21 REVISION 5 — THREAT MODEL AND FAILURE ANALYSIS

Revision: **R5**
Supersedes: R4 threat model
Role B findings addressed: P0-1, P1-5–P1-9, P2-4–P2-6
Authoritative subsystem: threat/failure analysis
Implementation authorization: **NONE**

## Trust boundaries

Telegram user, bot/CLI, lock-file inode/directory, SQLite DB/WAL, snapshot filesystem, providers, delivery, operator/backups, vendor licence, encryption policy.

## Failure matrix

| ID | Scenario | Control | Stop? |
|---|---|---|---|
| F-01 | netns/container lock bypass | same local inode flock | yes |
| F-02 | lock-file replacement | provisioned read-only dir/O_NOFOLLOW/fstat | yes |
| F-03 | TOCTOU/path race | openat + fd identity verification | yes |
| F-04 | fork inherits lock fd | atfork child close/CLOEXEC | yes |
| F-05 | writer commits after QUIESCING | BEGIN IMMEDIATE + write_mode read | yes |
| F-06 | GC selects before membership | GC denied unless write_mode OPEN; membership check | yes |
| F-07 | deletion crash | DELETE_INTENT/QUARANTINED/UNLINKED matrix | yes |
| F-08 | raw before D3/D9 | POLICY_RESOLUTION stage | yes |
| F-09 | audit rewrite | Mode A limitation | yes if trust needed |
| F-10 | SQLite busy/ENOSPC | retry/fail closed | yes |
| F-11 | power loss | WAL/FULL/integrity/restore | if corrupt |
| F-12 | stale worker | lease generation | yes |
| F-13 | Telegram ack loss | outbox unknown/duplicate | no |
| F-14 | qualification persistence failure | T5 no durable result | yes |
| F-15 | migration failure | version/rollback/forward | yes |
| F-16 | storage/outbox exhaustion | quota/dead-letter | yes |
| F-17 | backup marker mismatch | recovery required | yes |

## Stop conditions

Stop/abstain on lock failure, integrity failure, missing evidence, backup/GC inconsistency, D3/D9/D10 prohibition, qualification failure, or security incident.

**T21 R5 THREAT MODEL AND FAILURE ANALYSIS COMPLETE.**
