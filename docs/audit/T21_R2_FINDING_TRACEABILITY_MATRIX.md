# T21 REVISION 2 — FINDING TRACEABILITY MATRIX

Revision: **R2**
Supersedes: R1 traceability
Role B findings addressed: P1-1–P1-14; P2-1–P2-7
Authoritative subsystem: finding-to-test traceability
Implementation authorization: **NONE**

| Finding | Requirement | Design section | Control/data element | Failure scenario | Test | Expected/acceptance | Status |
|---|---|---|---|---|---|---|---|
| P1-1 | R2-LOCK-01 | Target §1; Current §3 | OS lock + metadata | two processes | T-LOCK-01/02/03/04 | second exits; no DB write | RESOLVED IN DESIGN |
| P1-2 | R2-SQLITE-01 | Durability §1–3 | PRAGMAs/transactions | crash/ENOSPC | T-SQL-01–04 | no partial durable result | RESOLVED IN DESIGN |
| P1-3 | R2-REPRO-01 | Repro §1–2 | run evidence schema | missing replay input | T-REPRO-01–03 | REPRO_EVIDENCE_MISSING or replay | RESOLVED IN DESIGN |
| P1-4 | R2-AUDIT-01 | Repro §3–4 | triggers/hash chain | update/truncate | T-AUD-01/02 | mutation denied; tamper detected | RESOLVED IN DESIGN |
| P1-5 | R2-OBS-01 | Target §6; Job §1 | observations | changed response | T-OBS-01/02 | new observation/run | RESOLVED IN DESIGN |
| P1-6 | R2-SNAP-01 | Snapshot §2–3 | publish protocol | crash windows | T-SNAP-01 | orphan/missing detected | RESOLVED IN DESIGN |
| P1-7 | R2-JOB-01 | Job §1–3 | job states/lease | stale worker | T-JOB-01/02/03 | stale commit rejected | RESOLVED IN DESIGN |
| P1-8 | R2-RET-01 | Security §3–4 | retention/licence | raw retention | T-RET-01 | downgraded/blocked | OWNER DECISION REQUIRED |
| P1-9 | R2-FK-01 | Schema §1–2 | FKs/indexes | orphan insert | T-FK-01 | FK violation | RESOLVED IN DESIGN |
| P1-10 | R2-GC-01 | Snapshot §4–5 | lifecycle/refs | GC race | T-SNAP-02 | GC blocked | RESOLVED IN DESIGN |
| P1-11 | R2-BAK-01 | Durability §3–4 | backup generation | active-write backup | T-BAK-01/02 | consistent generation | RESOLVED IN DESIGN |
| P1-12 | R2-LEASE-01 | Job §2 | renewal/generation | long run | T-JOB-02/03 | renew or reject | RESOLVED IN DESIGN |
| P1-13 | R2-TIME-01 | Repro §5 | UTC timestamp fields | clock skew | T-TIME-01 | fail closed/correct UTC | RESOLVED IN DESIGN |
| P1-14 | R2-SEC-01 | Security §1–2 | access/redaction | leak | T-SEC-01 | denied/redacted | RESOLVED IN DESIGN |
| P2-1 | R2-MIG-01 | Migration §1–5 | migration runner | partial migration | T-MIG-01/02 | rollback/forward | RESOLVED IN DESIGN |
| P2-2 | R2-TRACE-01 | this matrix | all controls | missing mapping | T-TRACE-01 | every finding mapped | RESOLVED IN DESIGN |
| P2-3 | R2-DUP-01 | Job §5 | D6 mechanism | duplicate request | T-DUP-01 | selected policy only | OWNER DECISION REQUIRED |
| P2-4 | R2-MIG-02 | Migration §1–4 | schema_version | unsupported version | T-MIG-02 | fail closed | RESOLVED IN DESIGN |
| P2-5 | R2-STORE-01 | Durability §1; Security §3 | quota/backlog | disk/outbox full | T-STORE-01 | alert/fail closed | RESOLVED IN DESIGN |
| P2-6 | R2-QUAL-01 | Target §4; Job §3 | T5 qualification/result | persistence failure | T-QUAL-02 | no durable qualified result | RESOLVED IN DESIGN |
| P2-7 | R2-TRACE-01 | this matrix | new controls | incomplete trace | T-TRACE-01 | all controls mapped | RESOLVED IN DESIGN |

## Unresolved

- P1-8/D3 licensing and P2-3/D6 duplicate policy remain owner decisions.
- No runtime evidence exists for any test.

**T21 R2 FINDING TRACEABILITY MATRIX COMPLETE.**
