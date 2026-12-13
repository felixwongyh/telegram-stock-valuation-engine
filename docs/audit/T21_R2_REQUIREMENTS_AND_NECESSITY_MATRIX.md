# T21 REVISION 2 — REQUIREMENTS AND NECESSITY MATRIX

Revision: **R2**
Supersedes: T21 original/R1 requirements matrix
Role B findings addressed: P1-1–P1-14; P2-1–P2-7
Authoritative subsystem: capability classification
Implementation authorization: **NONE**

## 1. Capability classification

| Capability | Classification | R2 requirement |
|---|---|---|
| Process lock | REQUIRED NOW | OS advisory lock; one process per DB |
| SQLite transactional store | REQUIRED NOW | WAL/FULL/FK/busy/checkpoint/backup contract |
| Immutable run/audit | REQUIRED NOW | DB restrictions + hash chain |
| Provider observations | REQUIRED NOW | Immutable per attempt |
| Snapshot publication/GC | REQUIRED NOW | lifecycle + reference protection |
| Job lifecycle/lease | REQUIRED NOW | atomic claim/renewal/fencing |
| Telegram outbox | REQUIRED NOW | at-least-once + duplicate policy hook |
| Backup/restore | REQUIRED NOW | generation-bound consistency |
| Migration/versioning | REQUIRED NOW | exclusive migration + rollback/forward |
| Qualification preservation | REQUIRED NOW | mandatory sequence |
| External CAS | NOT REQUIRED NOW | no external mutation |
| External anchor | NOT REQUIRED NOW | no external authority |
| Global identity ledger | NOT REQUIRED NOW | run/request IDs sufficient |
| KMS/HSM | NOT REQUIRED NOW | no signing requirement |
| Multi-instance replication | REQUIRED BEFORE MULTI-INSTANCE | separate architecture |

## 2. Finding requirements

| Finding | Requirement ID | Status | Test |
|---|---|---|---|
| P1-1 | R2-LOCK-01 | RESOLVED IN DESIGN | T-LOCK-* |
| P1-2 | R2-SQLITE-01 | RESOLVED IN DESIGN | T-SQL-* |
| P1-3 | R2-REPRO-01 | RESOLVED IN DESIGN | T-REPRO-* |
| P1-4 | R2-AUDIT-01 | RESOLVED IN DESIGN | T-AUD-* |
| P1-5 | R2-OBS-01 | RESOLVED IN DESIGN | T-OBS-* |
| P1-6 | R2-SNAP-01 | RESOLVED IN DESIGN | T-SNAP-* |
| P1-7 | R2-JOB-01 | RESOLVED IN DESIGN | T-JOB-* |
| P1-8 | R2-RET-01 | OWNER DECISION REQUIRED | T-RET-* |
| P1-9 | R2-FK-01 | RESOLVED IN DESIGN | T-FK-* |
| P1-10 | R2-GC-01 | RESOLVED IN DESIGN | T-GC-* |
| P1-11 | R2-BAK-01 | RESOLVED IN DESIGN | T-BAK-* |
| P1-12 | R2-LEASE-01 | RESOLVED IN DESIGN | T-JOB-* |
| P1-13 | R2-TIME-01 | RESOLVED IN DESIGN | T-TIME-* |
| P1-14 | R2-SEC-01 | RESOLVED IN DESIGN | T-SEC-* |
| P2-1 | R2-MIG-01 | RESOLVED IN DESIGN | T-MIG-* |
| P2-2 | R2-TRACE-01 | RESOLVED IN DESIGN | T-TRACE-* |
| P2-3 | R2-DUP-01 | OWNER DECISION REQUIRED (D6) | T-DUP-* |
| P2-4 | R2-MIG-02 | RESOLVED IN DESIGN | T-MIG-* |
| P2-5 | R2-STORE-01 | RESOLVED IN DESIGN | T-STORE-* |
| P2-6 | R2-QUAL-01 | RESOLVED IN DESIGN | T-QUAL-* |
| P2-7 | R2-TRACE-01 | RESOLVED IN DESIGN | T-TRACE-* |

## 3. Non-negotiable boundaries

- D1–D6 block implementation; D3/D6 require owner decisions.
- No external CAS/anchor/identity ledger/KMS/HSM.
- No claim of exactly-once execution or delivery.
- No raw retention without licence verification.
- Qualification cannot be bypassed by persistence.

**T21 R2 REQUIREMENTS AND NECESSITY MATRIX COMPLETE.**
