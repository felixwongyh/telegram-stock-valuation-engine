# T21 REVISION 3 — REQUIREMENTS AND NECESSITY MATRIX

Revision: **R3**
Supersedes: R2 requirements matrix
Role B findings addressed: P1-1–P1-16; P2-1–P2-9
Authoritative subsystem: requirement classification
Implementation authorization: **NONE**

## Capabilities

| Capability | Classification | Requirement |
|---|---|---|
| OS-native named lock | REQUIRED NOW | named mutex/semaphore; no pathname lock authority |
| SQLite WAL/FULL/FK | REQUIRED NOW | durability contract |
| Quiesced backup generation | REQUIRED NOW | one selected protocol |
| Reproducibility schema | REQUIRED NOW | field-level schema match |
| Audit checkpoints | REQUIRED NOW | durable chain checkpoints |
| Provider observations | REQUIRED NOW | immutable per attempt |
| Snapshot publication/GC | REQUIRED NOW | backup membership guards |
| Job lifecycle/lease | REQUIRED NOW | claim/renewal/fencing |
| Telegram outbox | REQUIRED NOW | at-least-once; D6 policy |
| Backup membership FKs | REQUIRED NOW | backup→snapshot relational integrity |
| Encryption-at-rest | OWNER DECISION D9 | gated by threat model |
| External CAS/anchor/ledger/KMS | NOT REQUIRED NOW | no external mutation/non-repudiation |

## Findings

| Finding | Requirement | Status | Test |
|---|---|---|---|
| P1-1 | R3-LOCK-01 | RESOLVED IN DESIGN | T-LOCK-* |
| P1-2/P1-11 | R3-BACKUP-01 | RESOLVED IN DESIGN | T-BAK-* |
| P1-3 | R3-REPRO-01 | RESOLVED IN DESIGN | T-REPRO-* |
| P1-4 | R3-AUDIT-01 | RESOLVED IN DESIGN | T-AUD-* |
| P1-5 | R3-OBS-01 | RESOLVED IN DESIGN | T-OBS-* |
| P1-6 | R3-SNAP-01 | RESOLVED IN DESIGN | T-SNAP-* |
| P1-7/P1-12 | R3-JOB-01 | RESOLVED IN DESIGN | T-JOB-* |
| P1-8 | R3-RET-01 | OWNER DECISION REQUIRED | T-RET-01 |
| P1-9/P1-15 | R3-FK-01 | RESOLVED IN DESIGN | T-FK-* |
| P1-10 | R3-GC-01 | RESOLVED IN DESIGN | T-GC-* |
| P1-13 | R3-TIME-01 | RESOLVED IN DESIGN | T-TIME-01 |
| P1-14/P2-9 | R3-SEC-01 | OWNER DECISION REQUIRED (D9) | T-SEC-* |
| P1-16 | R3-AUDIT-02 | RESOLVED IN DESIGN | T-AUD-02 |
| P2-1 | R3-MIG-01 | RESOLVED IN DESIGN | T-MIG-* |
| P2-2/P2-7/P2-8 | R3-TRACE-01 | RESOLVED IN DESIGN | T-TRACE-01 |
| P2-3 | R3-DUP-01 | OWNER DECISION REQUIRED (D6) | T-DUP-01 |
| P2-4 | R3-MIG-02 | RESOLVED IN DESIGN | T-MIG-* |
| P2-5 | R3-STORE-01 | RESOLVED IN DESIGN | T-STORE-01 |
| P2-6 | R3-QUAL-01 | RESOLVED IN DESIGN | T-QUAL-* |

D1–D6 and D9 block relevant implementation modes. No external distributed
infrastructure is adopted.

**T21 R3 REQUIREMENTS AND NECESSITY MATRIX COMPLETE.**
