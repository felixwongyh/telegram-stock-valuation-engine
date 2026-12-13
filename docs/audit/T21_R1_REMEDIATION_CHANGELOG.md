# T21 REVISION 1 — REMEDIATION CHANGELOG

Revision: **R1**
Supersedes: original T21 document set for remediation tracking
Role B findings addressed: P1-1 through P1-8; P2-1 through P2-3
Implementation authorization: **NONE**

## 1. P1 remediation status

| Finding | Status | Amendment | Verification |
|---|---|---|---|
| P1-1 single-instance enforcement | **ADDRESSED IN DESIGN** | R1 target §1: OS lock, one process per DB, CLI/bot exclusion, stale-lock manual recovery | second-process test; no DB open |
| P1-2 SQLite durability/concurrency | **ADDRESSED IN DESIGN** | R1 target §2–3: WAL, synchronous=FULL, FK, busy_timeout, checkpoint, integrity, transaction groups | PRAGMA assertions; crash/disk-full tests |
| P1-3 reproducibility | **ADDRESSED IN DESIGN** | R1 target §4–5: expanded schema, versions, assumptions, scenarios, sensitivity, MC seed/config, report/app/dependency versions, replay classes | replay schema test |
| P1-4 immutability | **ADDRESSED IN DESIGN** | R1 target §7: Level 2 DB restrictions + audit hash chain; corrections/invalidation; explicit admin limitation | update/delete/tamper tests |
| P1-5 provider observations | **ADDRESSED IN DESIGN** | R1 target §6: immutable observation per attempt; changed hash → new run; cache not archive | same/different response tests |
| P1-6 DB/snapshot consistency | **ADDRESSED IN DESIGN** | R1 target §8: temp→fsync→rename→manifest→DB registration; orphan/missing/hash recovery; backup/restore check | crash/orphan/missing tests |
| P1-7 job lifecycle | **ADDRESSED IN DESIGN** | R1 target §9: states, atomic claim, lease/generation, stale-worker rejection | duplicate/stale-worker tests |
| P1-8 raw retention/licensing | **ADDRESSED CONDITIONALLY** | R1 target §11: retention hierarchy + licensing register; raw retention `OWNER_REVIEW_REQUIRED` until verified | licence register + retention tests |

P1-8 cannot be unconditionally closed without owner/licence approval. The design
now fails closed/downgrades replay when raw retention is not permitted.

## 2. P2 remediation status

| Finding | Status | Amendment | Verification |
|---|---|---|---|
| P2-1 roadmap migration/rollback | **ADDRESSED** | R1 roadmap adds per-phase migration/rollback and acceptance | phase review |
| P2-2 traceability matrix | **ADDRESSED** | R1 test strategy §2 maps finding→control→test→evidence→acceptance | traceability audit |
| P2-3 Telegram duplicate semantics | **ADDRESSED IN DESIGN** | R1 target §12: duplicate request returns existing run with visible marker; D6 owner decision | duplicate-request test |

## 3. Remaining issues

| Issue | Severity | Status |
|---|---|---|
| Owner decisions D1–D8 unresolved | P1 blocking | OPEN — see owner register |
| Vendor licence for raw retention | P1 conditional | OPEN |
| SQLite production filesystem/durability evidence | P1 | NOT VERIFIED (no implementation) |
| Numerical determinism/bit-for-bit replay | P2 | NOT PROVEN |
| Privileged admin can bypass DB protections | P2 | DOCUMENTED LIMIT |
| Multi-instance deployment | P1 future | NOT SUPPORTED until PostgreSQL/lease design |

## 4. Self-review checklist

- All P1-1–P1-8 addressed in design: yes (P1-8 conditional).
- All P2-1–P2-3 addressed: yes.
- No new external CAS/anchor/identity ledger/KMS introduced: yes.
- SQLite limits stated: yes.
- Qualification preserved: yes, mandatory sequence.
- Telegram not exactly-once: yes, at-least-once + duplicate marker.
- Raw retention conditional: yes.
- Implementation authorized: **NO**.

**T21 R1 REMEDIATION CHANGELOG COMPLETE.**
