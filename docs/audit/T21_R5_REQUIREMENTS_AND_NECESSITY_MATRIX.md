# T21 REVISION 5 — REQUIREMENTS AND NECESSITY MATRIX

Revision: **R5**
Supersedes: R4 requirements matrix
Role B findings addressed: P0-1, P1-5–P1-9, P2-4–P2-6
Authoritative subsystem: requirement classification
Implementation authorization: **NONE**

| Capability | Classification | Requirement |
|---|---|---|
| Stable local lock-file inode | REQUIRED NOW | openat/O_NOFOLLOW/fstat/flock; provisioned read-only |
| Windows mutex ACL | REQUIRED NOW IF WINDOWS | configurable SID/SDDL; owner decision D10 |
| BEGIN IMMEDIATE admission | REQUIRED NOW | write_mode read inside write transaction |
| Backup/GC barrier | REQUIRED NOW | GC denied while write_mode != OPEN |
| Deletion reconciliation | REQUIRED NOW | exact DB/file/quarantine matrix |
| Policy gate lifecycle stage | REQUIRED NOW | before provider fetch/persistence |
| Audit Mode A | REQUIRED NOW | local tamper evidence only |
| Audit Mode B | NOT REQUIRED NOW | external anchor not approved |
| Repro schema | REQUIRED NOW | field-level replay |
| Provider observations | REQUIRED NOW | immutable per attempt |
| Jobs/outbox | REQUIRED NOW | lease/generation/at-least-once |
| External CAS/anchor/ledger/KMS | NOT REQUIRED NOW | no external mutation/non-repudiation |

## Findings

| Finding | Requirement | Status | Test |
|---|---|---|---|
| P0-1 netns lock bypass | R5-LOCK-01 | RESOLVED IN DESIGN | T-LOCK-11–16 |
| P1-5 TOCTOU/fork | R5-LOCK-02 | RESOLVED IN DESIGN | T-LOCK-13/14 |
| P1-6 writer drain | R5-BACKUP-01 | RESOLVED IN DESIGN | T-BAK-07/08 |
| P1-7 GC race | R5-GC-01 | RESOLVED IN DESIGN | T-GC-04/05 |
| P1-8 deletion recovery | R5-GC-02 | RESOLVED IN DESIGN | T-GC-06 |
| P1-9 policy gate | R5-POLICY-01 | OWNER DECISION REQUIRED | T-POL-02–04 |
| P2-4 Windows ACL | R5-LOCK-03 | OWNER DECISION REQUIRED (D10) | T-LOCK-15 |
| P2-5 marker | R5-BACKUP-02 | RESOLVED IN DESIGN | T-BAK-09 |
| P2-6 tests | R5-TEST-01 | RESOLVED IN DESIGN | registry |

D1–D6 and D9/D10 block affected modes.

**T21 R5 REQUIREMENTS AND NECESSITY MATRIX COMPLETE.**
