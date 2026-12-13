# T21 REVISION 1 — REQUIREMENTS AND NECESSITY MATRIX

Revision: **R1**
Supersedes: `T21_REQUIREMENTS_AND_NECESSITY_MATRIX.md`
Role B findings addressed: P1-1 through P1-8; P2-1 through P2-3
Implementation authorization: **NONE**

The original matrix remains the baseline. R1 adds explicit conditions and
requirements for the Role B P1 findings.

## 1. Capability matrix

| Capability | Requirement | Classification | R1 condition |
|---|---|---|---|
| Process-level single-instance lock | Prevent bot/CLI/two workers sharing DB | REQUIRED NOW | Lock file + OS lock; second process exits |
| SQLite WAL store | Durable local run/job/audit state | REQUIRED NOW | `synchronous=FULL`, FK on, busy timeout, checkpoint policy |
| Immutable run record | Historical audit | REQUIRED NOW | DB-level update/delete restrictions + audit hash chain |
| Raw observation archive | Replay without provider | REQUIRED NOW, conditional on licence | Raw snapshot where permitted; otherwise minimal evidence |
| Provider observation model | Distinguish attempts/responses | REQUIRED NOW | Immutable observation per attempt |
| Provider retry | Handle timeout/rate limit | REQUIRED NOW | Same request identity; changed content = new observation |
| Job lifecycle | Crash/stale worker recovery | REQUIRED NOW | Atomic claim, lease, generation, terminal states |
| Telegram outbox | Durable/partial delivery | REQUIRED NOW | At-least-once; duplicate marker; no exactly-once claim |
| DB↔snapshot manifest | Consistent restore | REQUIRED NOW | Write order + orphan/hash reconciliation |
| Qualification persistence | Preserve abstention | REQUIRED NOW | Qualification gate before model; refusal recorded |
| Backup/restore | History recovery | REQUIRED NOW | DB + snapshots + manifest; restore verification |
| External CAS | Cross-instance external writes | NOT REQUIRED NOW | No external mutation; future trigger |
| External anchor | External authoritative history | NOT REQUIRED NOW | No multi-party authority |
| Identity ledger | Global tx_id non-reuse | NOT REQUIRED NOW | `run_id`/request key sufficient |
| KMS/HSM | Signing/non-repudiation | NOT REQUIRED NOW | Future requirement only |
| Multi-instance replication | Multiple writers | REQUIRED BEFORE MULTI-INSTANCE | PostgreSQL/lease design first |

## 2. P1 remediation requirements

| Finding | Requirement | Revised document |
|---|---|---|
| P1-1 | Enforce one process per DB; lock acquisition/release/stale recovery | `T21_R1_TARGET_ARCHITECTURE_DESIGN.md` §3 |
| P1-2 | Exact SQLite PRAGMAs, transactions, checkpoint, disk-full, concurrency | R1 target §4 |
| P1-3 | Complete reproducibility fields and replay classes | R1 target §5–6 |
| P1-4 | Four immutability levels; DB restrictions; corrections/invalidation | R1 target §7 |
| P1-5 | Immutable provider observation; changed response → new run | R1 target §8 |
| P1-6 | Snapshot/DB write order, manifest, orphan/hash reconciliation | R1 target §9 |
| P1-7 | Job states, atomic claim, lease/generation, stale worker | R1 target §10 |
| P1-8 | Conditional retention hierarchy and licensing register | R1 target §11; owner register |

## 3. P2 remediation requirements

| Finding | Requirement | Revised document |
|---|---|---|
| P2-1 | Roadmap must specify data migration and rollback per phase | `T21_R1_IMPLEMENTATION_ROADMAP.md` |
| P2-2 | Traceability matrix requirement→component→test→evidence | `T21_R1_TEST_AND_EVIDENCE_STRATEGY.md` §2 |
| P2-3 | Telegram duplicate handling visible to user | R1 target §12; owner decision D6 |

## 4. Non-negotiable boundaries

- No implementation is authorized.
- No external CAS/anchor/identity ledger/KMS/HSM is introduced.
- Qualification remains mandatory and cannot be bypassed by persistence.
- Raw retention is conditional on vendor licensing.
- Historical reproducibility claims are downgraded when raw evidence is legally
  unavailable.

**T21 R1 REQUIREMENTS AND NECESSITY MATRIX COMPLETE.**
