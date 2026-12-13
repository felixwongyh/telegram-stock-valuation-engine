# T21 REVISION 2 — IMPLEMENTATION ROADMAP

Revision: **R2**
Supersedes: R1 roadmap
Role B findings addressed: P2-1, P2-4, P2-5
Authoritative subsystem: implementation phasing
Implementation authorization: **NONE**

No phase is authorized. Each phase needs owner authorization and independent review.

## 1. Phases

| Phase | Scope | Preconditions | Acceptance | Rollback |
|---|---|---|---|---|
| R2-P0 | Owner decisions D1–D8 | third review | register approved | N/A |
| R2-P1 | Lock + schema foundation | P0 | lock/PRAGMA/migration tests | remove feature flag |
| R2-P2 | Snapshot publication/GC | P1 | crash/GC tests | keep snapshots read-only |
| R2-P3 | Reproducibility + audit | P1/P2 | replay/audit tests | shadow tables |
| R2-P4 | Provider observations | P2/P3 | changed-response tests | dual-read |
| R2-P5 | Qualification-preserving integration | P3/P4 | refusal/persistence tests | old report path |
| R2-P6 | Job/outbox | P1/P3 | lease/duplicate tests | disable worker |
| R2-P7 | Backup/restore | P2/P3 | generation/restore drill | prior backup |
| R2-P8 | Migration/rollback | P1–P7 | failure/rollback tests | pre-migration backup |
| R2-P9 | Fault injection | P1–P8 | full matrix | feature flags |
| R2-P10 | Independent implementation-plan review | P0–P9 | review report | no deploy |
| R2-P11 | Owner authorization | P10 | written authorization | N/A |

## 2. Phase details

- R2-P0: resolve D1–D8; D3/D6 must be explicit.
- R2-P1: OS lock, PRAGMAs, schema V001–V005, migration runner.
- R2-P2: snapshot temp/fsync/rename/manifest/DB, GC state machine.
- R2-P3: run record, input manifest, audit chain, replay.
- R2-P4: observation per attempt, changed-hash new run.
- R2-P5: qualification mandatory before model; persistence failure no durable result.
- R2-P6: job claim/lease/renewal/generation; outbox at-least-once.
- R2-P7: backup generation, active-write boundary, restore verification.
- R2-P8: migration failure/rollback/forward recovery.
- R2-P9: fault injection; no phase may pass without evidence.
- R2-P10: independent review of implementation plan.
- R2-P11: owner authorization; implementation starts only after this.

## 3. Failure/rollback rules

Every phase must preserve pre-existing data and keep the old report path until
parity is proven. A failed migration restores the pre-migration backup. No phase
may delete audit/run/snapshot evidence to roll back.

## 4. Gate rule

Any unresolved P1/P2, owner decision, or failed test blocks the next phase. No
self-approval. Implementation authorization remains withheld.

**T21 R2 IMPLEMENTATION ROADMAP COMPLETE.**
